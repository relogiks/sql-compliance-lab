-- How much posted gross revenue can we certify in EUR?
WITH
expected AS (SELECT * FROM sales.orders),
observed AS (SELECT * FROM billing.invoices),
coverage AS (SELECT * FROM key_issues('expected','observed')),
terms AS (
    SELECT id, qty::HUGEINT * unit_cents AS net, tax_bps
    FROM expected
),
input_issues AS (
    SELECT * FROM feed_issues('orders')
    UNION ALL SELECT * FROM feed_issues('billing')
    UNION ALL SELECT * FROM seal_issues(
        (SELECT count(*) FROM terms), (SELECT coalesce(sum(net),0) FROM terms))
    UNION ALL SELECT * FROM coverage
    UNION ALL SELECT 'BAD_TERMS', id FROM expected
        WHERE qty IS NULL OR qty NOT BETWEEN 1 AND 1000000
           OR unit_cents IS NULL OR unit_cents NOT BETWEEN 1 AND 1000000000
           OR tax_bps IS NULL OR tax_bps NOT BETWEEN 0 AND 10000
    UNION ALL SELECT 'CURRENCY', id FROM observed WHERE currency IS DISTINCT FROM 'EUR'
    UNION ALL SELECT 'UNPOSTED', id FROM observed WHERE state IS DISTINCT FROM 'POSTED'
    UNION ALL SELECT 'BAD_GROSS', id FROM observed WHERE gross_cents IS NULL OR gross_cents <= 0
),
-- Round tax half up on each positive line using integer arithmetic.
lines AS (
    SELECT t.id, i.gross_cents, t.net + (t.net*t.tax_bps + 5000)//10000 AS due
    FROM terms t ANTI JOIN coverage c USING (id)
    JOIN observed i USING (id)
    WHERE t.net BETWEEN 1 AND 1000000000000000 AND t.tax_bps BETWEEN 0 AND 10000
),
report AS (
    SELECT 'EUR' AS id, count(*) AS invoices, sum(gross_cents) AS gross_cents
    FROM lines HAVING count(*) > 0
),
output_issues AS (
    SELECT 'LINE_MISMATCH' AS code, id FROM lines
    WHERE gross_cents > 0 AND gross_cents <> due
    UNION ALL SELECT 'TOTAL_MISMATCH', 'EUR' FROM report
    WHERE gross_cents IS DISTINCT FROM (SELECT sum(due) FROM lines)
       OR invoices <> (SELECT count(*) FROM lines)
),
issues AS (SELECT * FROM input_issues UNION ALL SELECT * FROM output_issues)
SELECT * FROM publish_report('report','issues');
