-- Common failure: inclusive end dates and no knowledge-time cut-off.
SELECT o.id, o.unit_cents AS charged, p.unit_cents AS listed
FROM sales.orders o JOIN pricing.history p USING (sku)
WHERE o.ordered_at BETWEEN p.valid_from AND coalesce(p.valid_to,'infinity'::TIMESTAMPTZ)
  AND o.unit_cents <> p.unit_cents;
