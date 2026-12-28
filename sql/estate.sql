-- A single, reproducible close of business. SET VARIABLE parcels = 100000 to scale up.
-- The staging tables deliberately admit faulty source rows.
CREATE SCHEMA control;
CREATE SCHEMA sales;
CREATE SCHEMA shipping;
CREATE SCHEMA carrier;
CREATE SCHEMA billing;
CREATE SCHEMA stock;
CREATE SCHEMA pricing;

CREATE MACRO as_of_time() AS TIMESTAMPTZ '2026-06-15 16:00:00+00';
CREATE MACRO day_start() AS TIMESTAMPTZ '2026-06-14 22:00:00+00';
CREATE MACRO batch_id() AS 'B17';

CREATE TEMP TABLE seed_rows AS
SELECT i, 'P' || (i+101) AS id, ['A','B','C'][i%3+1] AS sku,
       (1+(i//3)%4)::INTEGER AS qty,
       IF(i%3=2,26000,12000)::BIGINT AS unit_cents
FROM range(coalesce(getvariable('parcels')::INTEGER, 3)) t(i);

-- Control records are frozen separately before any fault is injected.
CREATE TABLE control.seal AS
SELECT batch_id() AS batch, count(*) AS parcels, coalesce(sum(unit_cents*qty),0) AS cents
FROM seed_rows;
CREATE TABLE control.feeds AS
SELECT source, batch_id() AS batch, true AS closed,
       as_of_time() - INTERVAL 5 MINUTE AS through_at
FROM (VALUES ('dispatch'),('carrier'),('orders'),('billing'),('stock'),('prices')) t(source);

CREATE TABLE sales.orders AS
SELECT id, sku, qty, unit_cents, 2100 AS tax_bps,
       TIMESTAMPTZ '2026-06-15 09:00:00+00' + (i%60)*INTERVAL 1 MINUTE AS ordered_at
FROM seed_rows;
CREATE TABLE shipping.manifest AS
SELECT id, IF(i%2=0,'N','S') AS depot, qty*unit_cents AS declared_cents,
       TIMESTAMPTZ '2026-06-15 17:00:00+02' AS cutoff_at
FROM seed_rows;
CREATE TABLE shipping.depots AS
SELECT * FROM (VALUES ('N','North'),('S','South')) t(depot, name);
CREATE TABLE carrier.receipts AS
SELECT id, TIMESTAMPTZ '2026-06-15 15:00:00+00' +
       CASE WHEN i%100=1 THEN INTERVAL 7 MINUTE
            WHEN i%100=2 THEN INTERVAL 0 MINUTE
            ELSE -INTERVAL 10 MINUTE END AS accepted_at
FROM seed_rows;
CREATE TABLE billing.invoices AS
SELECT id, 'EUR' AS currency, 'POSTED' AS state,
       (qty*unit_cents*121//100)::BIGINT AS gross_cents
FROM seed_rows;
DROP TABLE seed_rows;

-- Three stock items, six expected movement documents and a separate physical count.
CREATE TABLE stock.opening AS
SELECT * FROM (VALUES ('A',100),('B',200),('C',300)) t(id,units);
CREATE TABLE control.movement_ids AS SELECT 'M'||i AS id FROM range(1,7) t(i);
CREATE TABLE stock.movements AS
SELECT id, sku, kind, units, day_start()+INTERVAL 12 HOUR AS moved_at
FROM (VALUES ('M1','A','IN',10), ('M2','A','OUT',5), ('M3','B','IN',20),
             ('M4','B','OUT',12), ('M5','C','IN',30), ('M6','C','OUT',4))
    t(id,sku,kind,units);
CREATE TABLE stock.counts AS
SELECT id, units::DOUBLE AS measured FROM (VALUES ('A',105),('B',208),('C',326)) t(id,units);

-- Price A changes at exactly the first order's instant. A backdated correction
-- was recorded the next day. It must not leak into the original close.
CREATE TABLE pricing.history AS
SELECT price_id, sku, starts::TIMESTAMPTZ AS valid_from, ends::TIMESTAMPTZ AS valid_to,
       learned::TIMESTAMPTZ AS recorded_at, cents::BIGINT AS unit_cents
FROM (VALUES
 ('A1','A','2026-01-01 00:00:00+00','2026-06-15 09:00:00+00','2025-12-31 00:00:00+00',11000),
 ('A2','A','2026-06-15 09:00:00+00',NULL,              '2026-06-14 00:00:00+00',12000),
 ('A2','A','2026-06-15 09:00:00+00',NULL,              '2026-06-16 00:00:00+00',12050),
 ('B1','B','2026-01-01 00:00:00+00',NULL,              '2025-12-31 00:00:00+00',12000),
 ('C1','C','2026-01-01 00:00:00+00',NULL,              '2025-12-31 00:00:00+00',26000)
) p(price_id,sku,starts,ends,learned,cents);
