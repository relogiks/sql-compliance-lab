-- One sealed dispatch batch, one row per parcel in each input.
-- The caller materialises this whole statement in a fresh private destination.
WITH
expected AS NOT MATERIALIZED (SELECT * FROM manifest),
observed AS NOT MATERIALIZED (SELECT * FROM receipts),

-- The dispatch office supplies the closed-batch control independently.
-- Missing control records and unknown closure states must fail as well.
batch_issues AS (
    SELECT 'BATCH_NOT_CONFIRMED' AS reason, '<batch>' AS parcel_id
    WHERE NOT EXISTS (
        SELECT 1 FROM batch_control
        WHERE (SELECT count(*) FROM batch_control) = 1
          AND is_closed IS TRUE
          AND parcel_count = (SELECT count(*) FROM expected)
          AND total_cents = (SELECT coalesce(sum(declared_cents), 0) FROM expected)
    )
),

-- One row per source occurrence. UNION ALL preserves duplicate evidence.
-- Independent markers count rows even when an event time or amount is NULL.
exceptions AS (
    SELECT parcel_id, count(m) AS manifest_n, count(r) AS receipt_n
    FROM (
        SELECT parcel_id, 1 AS m, NULL AS r FROM expected
        UNION ALL
        SELECT parcel_id, NULL AS m, 1 AS r FROM observed
    ) occurrences
    -- Keep NULL keys from opposite sources apart, as in the original full join.
    GROUP BY parcel_id, (parcel_id IS NULL AND m IS NULL)
    HAVING count(m) <> 1 OR count(r) <> 1
),
bad_keys AS (
    SELECT 'MISSING_RECEIPT' AS reason, parcel_id FROM exceptions WHERE receipt_n = 0
    UNION ALL SELECT 'DUPLICATE_RECEIPT', parcel_id FROM exceptions WHERE receipt_n > 1
    UNION ALL SELECT 'UNEXPECTED_RECEIPT', parcel_id FROM exceptions WHERE manifest_n = 0
    UNION ALL SELECT 'DUPLICATE_MANIFEST_KEY', parcel_id FROM exceptions WHERE manifest_n > 1
),
input_issues AS (
    SELECT * FROM bad_keys
    UNION ALL SELECT 'BAD_MANIFEST_ROW', parcel_id FROM expected
        WHERE parcel_id IS NULL OR trim(parcel_id) = ''
           OR cutoff_at IS NULL OR NOT isfinite(cutoff_at)
           OR declared_cents IS NULL OR declared_cents <= 0
    UNION ALL SELECT 'BAD_RECEIPT', parcel_id FROM observed
        WHERE parcel_id IS NULL OR trim(parcel_id) = ''
           OR accepted_at IS NULL OR NOT isfinite(accepted_at)
),

-- The deadline rule occurs once. Exclude invalid keys from calculation
-- while retaining their violations as reasons to withhold the entire report.
late AS (
    SELECT m.parcel_id, m.depot_id, m.declared_cents
    FROM expected m
    ANTI JOIN bad_keys b USING (parcel_id)
    JOIN observed r USING (parcel_id)
    WHERE r.accepted_at > m.cutoff_at
),
report AS (
    SELECT l.parcel_id, d.depot_name, l.declared_cents
    FROM late l JOIN depots d USING (depot_id)
),

-- Confirm a one-to-one enrichment for each late parcel, even if the join lost it.
-- There is no need to look up a depot for a parcel absent from this report.
output_issues AS (
    SELECT CASE WHEN count(r.parcel_id) = 0 THEN 'DEPOT_MISSING'
                WHEN count(r.parcel_id) > 1 THEN 'JOIN_MULTIPLIED'
                ELSE 'BAD_ENRICHMENT' END AS reason, l.parcel_id
    FROM late l LEFT JOIN report r USING (parcel_id)
    GROUP BY l.parcel_id, l.declared_cents
    HAVING count(r.parcel_id) <> 1
        OR count(nullif(trim(r.depot_name), '')) <> 1
        OR min(r.declared_cents) IS DISTINCT FROM l.declared_cents
),
issues AS (
    SELECT * FROM batch_issues
    UNION ALL SELECT * FROM input_issues
    UNION ALL SELECT * FROM output_issues
),
diagnostics AS (
    SELECT string_agg(reason || ' [' || coalesce(parcel_id, '?') || ']',
                      ', ' ORDER BY reason, parcel_id) AS detail
    FROM (SELECT * FROM issues ORDER BY reason, parcel_id LIMIT 10) sample_issues
    HAVING count(*) > 0
)

-- This second branch depends on the violations even if report has no rows.
-- Do not apply a preview limit or stream provisional rows to a consumer.
SELECT parcel_id, depot_name, declared_cents
FROM report WHERE NOT EXISTS (SELECT 1 FROM issues)
UNION ALL
SELECT NULL, NULL, NULL FROM diagnostics WHERE error('REFUSED | ' || detail);
