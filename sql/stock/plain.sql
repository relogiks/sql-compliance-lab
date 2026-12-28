WITH movements AS (
    SELECT sku AS id, sum(CASE WHEN kind='IN' THEN units ELSE -units END) AS delta
    FROM stock.movements GROUP BY sku
)
SELECT o.id, o.units + coalesce(m.delta,0) AS book, c.measured
FROM stock.opening o JOIN stock.counts c USING (id) LEFT JOIN movements m USING (id)
WHERE c.measured < o.units + coalesce(m.delta,0);
