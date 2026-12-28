-- Shared SQL primitives. Each checked query chooses its own obligations.
-- All issue relations expose (code, id). The report has a VARCHAR id.
CREATE MACRO feed_issues(feed_name) AS TABLE
WITH state AS (
    SELECT count(*) AS n, first(batch) AS batch, first(closed) AS closed,
           first(through_at) AS watermark
    FROM control.feeds WHERE source = feed_name
),
checked AS (
    SELECT CASE WHEN n = 0 THEN 'FEED_MISSING'
                WHEN n > 1 THEN 'FEED_AMBIGUOUS'
                WHEN batch IS DISTINCT FROM batch_id() THEN 'WRONG_BATCH'
                WHEN closed IS NOT TRUE THEN 'NOT_CLOSED'
                WHEN watermark IS NULL OR NOT isfinite(watermark) THEN 'NO_WATERMARK'
                WHEN watermark > as_of_time() THEN 'FUTURE_FEED'
                WHEN watermark < as_of_time()-INTERVAL 15 MINUTE THEN 'STALE_FEED'
           END AS code
    FROM state
)
SELECT code, feed_name AS id FROM checked WHERE code IS NOT NULL;

CREATE MACRO seal_issues(actual_n, actual_cents) AS TABLE
SELECT 'SEAL_MISMATCH' AS code, batch_id() AS id
WHERE NOT EXISTS (
    SELECT 1 FROM control.seal
    WHERE (SELECT count(*) FROM control.seal) = 1 AND batch = batch_id()
      AND parcels = actual_n AND cents = actual_cents
);

-- Compare occurrences, including bad keys. Group each source's NULLs separately.
CREATE MACRO key_issues(wanted, found) AS TABLE
WITH occurrences AS (
    SELECT id, 1 AS lhs, NULL AS rhs FROM query_table(wanted)
    UNION ALL
    SELECT id, NULL AS lhs, 1 AS rhs FROM query_table(found)
),
exceptions AS (
    SELECT id, count(lhs) AS n_left, count(rhs) AS n_right
    FROM occurrences
    GROUP BY id, (id IS NULL AND lhs IS NULL)
    HAVING count(lhs) <> 1 OR count(rhs) <> 1 OR id IS NULL OR trim(id) = ''
)
SELECT 'BAD_KEY' AS code, id FROM exceptions WHERE id IS NULL OR trim(id) = ''
UNION ALL SELECT 'MISSING', id FROM exceptions WHERE n_right=0
UNION ALL SELECT 'UNEXPECTED', id FROM exceptions WHERE n_left=0
UNION ALL SELECT 'DUPLICATE_EXPECTED', id FROM exceptions WHERE n_left>1
UNION ALL SELECT 'DUPLICATE_OBSERVED', id FROM exceptions WHERE n_right>1;

-- An independent error branch also fires for a report with no candidate rows.
-- Bound diagnostics and sort them so fault-injection tests can assert exact keys.
CREATE MACRO publish_report(candidates, failures) AS TABLE
WITH problems AS (SELECT * FROM query_table(failures)),
sampled AS (SELECT code, id FROM problems ORDER BY code, id LIMIT 10),
message AS (
    SELECT to_json(struct_pack(
        total := (SELECT count(*) FROM problems),
        sample := list(struct_pack(code := code, id := id) ORDER BY code, id)
    )) AS detail
    FROM sampled HAVING count(*) > 0
)
SELECT * FROM query_table(candidates) WHERE NOT EXISTS (SELECT 1 FROM problems)
UNION ALL BY NAME
SELECT NULL::VARCHAR AS id FROM message WHERE error('REFUSED | ' || detail);
