-- Which orders differ from the price list as we knew it at the close?
WITH
orders AS (SELECT * FROM sales.orders),
versions AS (
    SELECT * FROM pricing.history
    WHERE recorded_at <= as_of_time() AND isfinite(recorded_at)
    QUALIFY dense_rank() OVER (PARTITION BY price_id ORDER BY recorded_at DESC) = 1
),
input_issues AS (
    SELECT * FROM feed_issues('orders')
    UNION ALL SELECT * FROM feed_issues('prices')
    UNION ALL SELECT * FROM seal_issues(
        (SELECT count(*) FROM orders),
        (SELECT coalesce(sum(unit_cents::HUGEINT*qty),0) FROM orders))
    UNION ALL SELECT 'BAD_ORDER_KEY', id FROM orders GROUP BY id
        HAVING count(*) <> 1 OR id IS NULL OR trim(id)=''
    UNION ALL SELECT 'BAD_ORDER', id FROM orders
        WHERE ordered_at IS NULL OR ordered_at < day_start() OR ordered_at >= as_of_time()
           OR sku IS NULL OR trim(sku)='' OR unit_cents IS NULL OR unit_cents <= 0
           OR qty IS NULL OR qty <= 0
    UNION ALL SELECT 'NO_KNOWLEDGE_TIME', price_id FROM pricing.history
        WHERE recorded_at IS NULL OR NOT isfinite(recorded_at)
    UNION ALL SELECT 'VERSION_TIE', price_id FROM versions GROUP BY price_id HAVING count(*) > 1
    UNION ALL SELECT 'BAD_PRICE', price_id FROM versions
        WHERE price_id IS NULL OR trim(price_id)='' OR sku IS NULL OR trim(sku)=''
           OR unit_cents IS NULL OR unit_cents <= 0 OR valid_from IS NULL OR NOT isfinite(valid_from)
           OR (valid_to IS NOT NULL AND (NOT isfinite(valid_to) OR valid_to <= valid_from))
),
matches AS (
    SELECT o.id, o.unit_cents AS charged, p.unit_cents AS listed
    FROM orders o JOIN versions p ON o.sku=p.sku AND o.ordered_at>=p.valid_from
        AND (o.ordered_at<p.valid_to OR p.valid_to IS NULL)
),
output_issues AS (
    SELECT CASE WHEN count(m.id)=0 THEN 'PRICE_GAP' ELSE 'PRICE_OVERLAP' END AS code, o.id
    FROM orders o LEFT JOIN matches m USING (id)
    GROUP BY o.id HAVING count(m.id) <> 1
),
report AS (SELECT * FROM matches WHERE charged <> listed),
issues AS (SELECT * FROM input_issues UNION ALL SELECT * FROM output_issues)
SELECT * FROM publish_report('report','issues');
