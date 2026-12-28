-- Inputs are three snapshots scoped to one dispatch batch.
-- A parcel handed over exactly at its cut-off is on time.
SELECT m.parcel_id, d.depot_name, m.declared_cents
FROM manifest m
JOIN receipts r USING (parcel_id)
JOIN depots d USING (depot_id)
WHERE r.accepted_at > m.cutoff_at
ORDER BY m.parcel_id;
