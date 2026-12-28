-- Which parcels missed their handover deadline? Require the complete list.
WITH
expected AS NOT MATERIALIZED (SELECT * FROM shipping.manifest),
observed AS NOT MATERIALIZED (SELECT * FROM carrier.receipts),
coverage AS (SELECT * FROM key_issues('expected', 'observed')),
input_issues AS (
    SELECT * FROM feed_issues('dispatch')
    UNION ALL SELECT * FROM feed_issues('carrier')
    UNION ALL SELECT * FROM seal_issues(
        (SELECT count(*) FROM expected),
        (SELECT coalesce(sum(declared_cents),0) FROM expected))
    UNION ALL SELECT * FROM coverage
    UNION ALL SELECT 'INVALID_VALUE', id FROM expected
        WHERE declared_cents IS NULL OR declared_cents <= 0
    UNION ALL SELECT 'BAD_CUTOFF', id FROM expected
        WHERE cutoff_at IS NULL OR cutoff_at NOT BETWEEN day_start() AND as_of_time()
    UNION ALL SELECT 'BAD_RECEIPT_TIME', id FROM observed
        WHERE accepted_at IS NULL OR accepted_at NOT BETWEEN day_start() AND as_of_time()
),
late AS (
    SELECT m.id, m.depot, m.declared_cents
    FROM expected m ANTI JOIN coverage c USING (id)
    JOIN observed r USING (id)
    WHERE r.accepted_at > m.cutoff_at
),
report AS (
    SELECT l.id, d.name AS depot_name, l.declared_cents
    FROM late l JOIN shipping.depots d USING (depot)
),
output_issues AS (
    SELECT CASE WHEN count(r.id)=0 THEN 'DEPOT_MISSING'
                WHEN count(r.id)>1 THEN 'JOIN_MULTIPLIED'
                ELSE 'BAD_ENRICHMENT' END AS code, l.id
    FROM late l LEFT JOIN report r USING (id)
    GROUP BY l.id, l.declared_cents
    HAVING count(r.id) <> 1 OR count(nullif(trim(r.depot_name),'')) <> 1
        OR min(r.declared_cents) IS DISTINCT FROM l.declared_cents
),
issues AS (SELECT * FROM input_issues UNION ALL SELECT * FROM output_issues)
SELECT * FROM publish_report('report','issues');
