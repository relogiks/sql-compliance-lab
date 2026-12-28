# Can a SQL query refuse to answer?

This small experiment compares two reports of late parcel handovers. It uses synthetic data, runs locally and calls no external service. Start with the three rows below. The timings are an optional second experiment.

| Warehouse manifest | Declared value | Carrier acceptance, local time | Agreed cut-off |
| --- | ---: | ---: | ---: |
| P101, North | €120 | 16:50 | 17:00 |
| P102, South | €120 | 17:07 | 17:00 |
| P103, North | €260 | 17:00 | 17:00 |

The warehouse supplies the set of expected IDs. A separate closing record confirms the batch contains three parcels worth €500. The carrier provides a final receipt for each parcel. We want every parcel accepted **after** its cut-off, together with the depot name and declared value. Exactly on time counts as on time.

Replace P102's receipt with a copy of P101's. The manifest joined to the carrier file still has three rows worth €500. The ordinary query now returns an empty list. The checked query refuses publication and identifies both keys.

## Run locally

The captured runs used CPython 3.12.16 on Linux. From the extracted directory, the following commands work in a macOS or Linux shell with Python 3.12 installed.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
.venv/bin/python measure.py
```

On Windows use `py -3.12 -m venv .venv` and replace `.venv/bin/python` with `.venv\Scripts\python.exe`. The timing run is optional and uses DuckDB 2.0 profiling. The main runner exits unsuccessfully if the observed decisions, counterexamples or execution probes change. It uses independent expected rows and messages. The test deliberately passes when it can reproduce each of the two known blind spots. If a change fixes one of them, revisit the stated limitation and its test.

To try the SQL by hand, run `fixtures.sql`, `conventional.sql` and `checked.sql` in the same fresh DuckDB session. Change the data with the following statements and repeat the two reports. To exercise publication, prefix the entire checked WITH query with `CREATE TEMP TABLE approved AS` in a fresh run, as the Python runner does.

```sql
DELETE FROM receipts WHERE parcel_id = 'P102';
INSERT INTO receipts SELECT * FROM receipts WHERE parcel_id = 'P101';
```

## Read the evidence

- `fixtures.sql` supplies the three inputs plus the two-row depot lookup. The timestamps use explicit offsets. P103's 15:00 UTC receipt equals the 17:00 cut-off at UTC+02. Amounts are integer euro cents.
- `conventional.sql` is the ordinary report. `checked.sql` adds batch closure, key coverage, value checks, a reconciliation of the depot join and a final refusal condition. The single deadline comparison in the checked query determines lateness. A duplicate receipt is a violation, never an invitation to select one arbitrarily.
- `run.py` uses Polars to vary a typed receipt frame. DuckDB snapshots that input, evaluates both reports and returns approved data to Polars via Arrow. The SQL-only path needs no DataFrame library. The test harness checks the result against fixed examples and verifies that a refused statement left no approved table.
- `results/` contains the exact logs for DuckDB 1.4.5, 1.5.6 and 2.0.1, with Polars 2.2.0 and PyArrow 25.0.1. To repeat a historical run, change only the DuckDB version in a separate environment and run `run.py`. Each log has 19 expected decisions, two deliberately undetected errors and six execution probes. The first two numeric columns describe the manifest–receipt join before the depot lookup or late filter.
- `measure.py` compares a clean workload of 100,000 parcels, 1% late. Both statements produce identical unsorted tables. The figures in `results/measurement.txt` compare checking with doing no checks. They say nothing about the cost of a separate implementation of equivalent checks. Peak buffer memory includes the database buffers and excludes some process allocations. It is not process RSS.

## What qualifies as a result?

| Observation | Meaning for this report |
| --- | --- |
| Successful statement, rows present | The report passed the stated checks. |
| Successful statement, empty table | The checked population contained no late handovers. A closed zero-parcel batch is valid. |
| Refusal with diagnostics | The available evidence failed a declared condition. No report was created. |
| Any other execution failure | Report unavailable. The runner propagates the error. |

The refusal branch reads the issues even if the late list is empty. The query also suppresses candidate rows when any issue exists. Diagnostics show up to ten ordered issue samples. A preview, an unused CTE or an expression in an unused column can evade evaluation. Always execute the whole, fixed statement against a pinned snapshot. Use a fresh private destination and expose only a completed result. This exercise stops at a temporary DuckDB table. It tests no external publication mechanism, access controls or durable records of failure.

## Boundaries worth discussing

**Can one reliable late receipt answer a different question?** In `missing_other`, P102 is seven minutes late and P103 is missing. That receipt can establish that at least one parcel was late, assuming reliable identity and timestamps. The full list remains unverified. A system offering the narrower answer should authorise and test that claim separately. The demo implements only the full list.

**Can the checks be wrong together?** Swap P101 and P102 receipt IDs while preserving times. Every key appears once and the wrong parcel passes. Change the sole comparison from `>` to `>=` and P103 appears as well. A trusted event source and an independent rule example address different problems.

**What did we assume?** Each input is already scoped to a single closed batch. IDs and event times carry the agreed business meaning. A receipt is the carrier's final acceptance event, not a raw scan. In a live system, establish the batch ID, cut-off calendar, source versions, correction policy and as-of time independently. No experiment here verifies source honesty, cross-system snapshot consistency, holiday rules, daylight-saving transitions or late restatements.

## Compare DuckDB implementations

Open `PERFORMANCE.md` for the MINUS/EXCEPT analysis, measured timings and an explanation of the plans. The checked variants in `queries/` are complete, readable SQL statements. Use `fixtures.sql` once first. Start with `queries/one_group.sql`, the fastest checked version in this exercise. `variants.py` generates these alternatives from the same reference report, so the shared deadline, batch and output checks stay aligned.

```sh
.venv/bin/python verify_variants.py
.venv/bin/python compare.py > my-comparison.csv
```

The first command adds eight cases to the original 19 and verifies all eight checked implementations, including duplicate IDs on both sides. The second runs the longer timing exercise on DuckDB 2.0.1. It compares a one-way membership question separately from the end-to-end report. It creates in-memory tables of up to one million parcels, so allow spare memory and a few minutes. The included CSV preserves the individual times and selected profiler metrics. Its `anti_joins` column counts anti joins among the join operators. The two timing scripts run independently. Use the same CSV when comparing alternatives.
