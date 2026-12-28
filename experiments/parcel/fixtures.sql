-- One immutable batch per run. Times are instants with explicit offsets.
-- The header and manifest are held outside the carrier receipt feed.
CREATE TEMP TABLE batch_control AS
SELECT * FROM (VALUES (TRUE, 3, 50000::BIGINT)) b(is_closed, parcel_count, total_cents);

CREATE TEMP TABLE manifest AS
SELECT * FROM (VALUES
    ('P101', 'N', 12000::BIGINT, TIMESTAMPTZ '2026-06-15 17:00:00+02'),
    ('P102', 'S', 12000::BIGINT, TIMESTAMPTZ '2026-06-15 17:00:00+02'),
    ('P103', 'N', 26000::BIGINT, TIMESTAMPTZ '2026-06-15 17:00:00+02')
) m(parcel_id, depot_id, declared_cents, cutoff_at);

CREATE TEMP TABLE receipts AS
SELECT * FROM (VALUES
    ('P101', TIMESTAMPTZ '2026-06-15 16:50:00+02'),
    ('P102', TIMESTAMPTZ '2026-06-15 17:07:00+02'),
    ('P103', TIMESTAMPTZ '2026-06-15 15:00:00+00')
) r(parcel_id, accepted_at);

CREATE TEMP TABLE depots AS
SELECT * FROM (VALUES ('N', 'North'), ('S', 'South')) d(depot_id, depot_name);
