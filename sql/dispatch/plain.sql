SELECT m.id, d.name AS depot_name, m.declared_cents
FROM shipping.manifest m JOIN carrier.receipts r USING (id)
JOIN shipping.depots d USING (depot)
WHERE r.accepted_at > m.cutoff_at;
