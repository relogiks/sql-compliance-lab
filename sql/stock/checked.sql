-- Which items are short? A measured shortage is a legitimate result.
WITH
opening AS (SELECT * FROM stock.opening),
counts AS (SELECT * FROM stock.counts),
tickets AS (SELECT * FROM control.movement_ids),
events AS (SELECT * FROM stock.movements),
count_keys AS (SELECT * FROM key_issues('opening','counts')),
event_keys AS (SELECT * FROM key_issues('tickets','events')),
input_issues AS (
    SELECT * FROM feed_issues('stock')
    UNION ALL SELECT 'COUNT_'||code, id FROM count_keys
    UNION ALL SELECT 'EVENT_'||code, id FROM event_keys
    UNION ALL SELECT 'BAD_OPENING', id FROM opening WHERE units IS NULL OR units < 0
    UNION ALL SELECT 'BAD_MEASUREMENT', id FROM counts
        WHERE measured IS NULL OR NOT isfinite(measured) OR measured < 0 OR measured <> floor(measured)
    UNION ALL SELECT 'UNKNOWN_ITEM', e.id FROM events e
        WHERE NOT EXISTS (SELECT 1 FROM opening o WHERE o.id=e.sku)
    UNION ALL SELECT 'BAD_MOVEMENT', id FROM events
        WHERE kind IS NULL OR kind NOT IN ('IN','OUT') OR units IS NULL OR units <= 0
    UNION ALL SELECT 'WRONG_PERIOD', id FROM events
        WHERE moved_at IS NULL OR moved_at < day_start() OR moved_at >= as_of_time()
),
movements AS (
    SELECT sku, sum(CASE kind WHEN 'IN' THEN units::BIGINT WHEN 'OUT' THEN -units::BIGINT END) AS delta
    FROM events ANTI JOIN event_keys USING (id)
    GROUP BY sku
),
balances AS (
    SELECT o.id, o.units + coalesce(m.delta,0) AS book, c.measured
    FROM opening o ANTI JOIN count_keys USING (id)
    JOIN counts c USING (id) LEFT JOIN movements m ON m.sku=o.id
),
output_issues AS (
    SELECT 'NEGATIVE_BOOK' AS code, id FROM balances WHERE book < 0
    UNION ALL SELECT 'STOCK_SCOPE', 'stock'
        WHERE NOT EXISTS (SELECT 1 FROM opening)
),
report AS (SELECT id, book, measured FROM balances WHERE measured < book),
issues AS (SELECT * FROM input_issues UNION ALL SELECT * FROM output_issues)
SELECT * FROM publish_report('report','issues');
