# SQL Compliance Lab

Reproducible DuckDB experiments showing when SQL queries should return a result, return no rows or refuse to answer.

**Companion to the proposed article *AI Models and Data: How to Avoid Hallucinations When the SQL Is Correct*.**

Ask an AI assistant which parcels missed the five o’clock handover. The database finds no late receipts. Can the assistant say *all parcels were on time*? Try the two cases below. Both return the same empty list from the ordinary query. Only one supports the conclusion.

| Case | What happened | Ordinary SQL | Checked SQL |
| --- | --- | --- | --- |
| [D02](cases/dispatch.toml) | All three parcels arrived on time | No rows | Valid empty list |
| [D03](cases/dispatch.toml) | The only late receipt vanished. Another €120 receipt appears twice. | No rows | Refused · P102 missing, P101 duplicated |

In D03 the joined record count is still three and the declared value is still €500. A common table expression (CTE) counts occurrences against an independent manifest. The same SQL statement calculates lateness and checks that the depot join preserved every selected parcel. A separate branch raises an error even if the report would otherwise contain no rows.

**[Browse the 69 cases](INVENTORY.md)** · **[Read the dispatch SQL](sql/dispatch/checked.sql)** · **[Inspect the reusable SQL checks](sql/contracts.sql)** · **[Understand the data](docs/estate.md)**

## Run the experiment

Use Python 3.12. The core lab needs only DuckDB. All input data is synthetic. No API key, model or external database is needed.

```sh
git clone https://github.com/relogiks/sql-compliance-lab.git
cd sql-compliance-lab
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python lab.py demo D02
python lab.py demo D03
python lab.py check
```

On Windows use `py -3.12 -m venv .venv` and activate with `.venv\Scripts\Activate.ps1` in PowerShell. Each demo prints the question behind the test, the ordinary answer, the checked answer and the expected outcome. For D03, look for these two entries in the refusal.

```json
[
  {"code": "DUPLICATE_OBSERVED", "id": "P101"},
  {"code": "MISSING", "id": "P102"}
]
```

## Four questions, four contracts

| Report | Useful cases | Compare SQL |
| --- | --- | --- |
| Dispatch | D03 hides a late parcel. D05 has one known delay and an incomplete list. D20 has stale evidence. | [Ordinary](sql/dispatch/plain.sql) · [Checked](sql/dispatch/checked.sql) |
| Billing | B02 has two opposite errors that cancel to the cent. B10 tests a half-cent tax boundary. | [Ordinary](sql/billing/plain.sql) · [Checked](sql/billing/checked.sql) |
| Stock | S02 is a real shortage. S03 is a NaN sensor reading. S14 tests local midnight. | [Ordinary](sql/stock/plain.sql) · [Checked](sql/stock/checked.sql) |
| Pricing | P01 excludes a future correction. P04 and P05 expose ambiguous historical matches. | [Ordinary](sql/pricing/plain.sql) · [Checked](sql/pricing/checked.sql) |

The checked SQL defines which conditions prevent publication. Python sets up the inputs, executes the whole statement into a fresh private table and checks the outcome against independent examples. Each report uses named CTEs and explicitly invokes the shared contracts it needs. The lab tests data integrity and report-specific business rules. It makes no claim of regulatory certification.

## Inspect a real DuckDB file

```sh
python lab.py build clean.duckdb --parcels 100000
python lab.py report dispatch clean.duckdb
python lab.py build broken.duckdb --case D03
python lab.py report dispatch broken.duckdb
```

The runner refuses to overwrite an existing file. The last command deliberately exits with status 2. Open either database in a DuckDB client and run a checked SQL file directly. Its macros are stored in the database. The result preview is limited to ten rows **after** full materialisation. The response includes the total row count.

## From SQL to a model answer

Run `python ai_example.py` to see the JSON an application could give an assistant. A valid empty result carries an empty list. A refusal carries a null answer and diagnostics. In D05 there is evidence of at least one late handover. The complete-list report still refuses because a receipt is missing. A narrower question would need its own contract.

This is a deterministic interface demonstration. No AI model was evaluated. An application must also stop callers bypassing the checked operation, treating errors as empty results or presenting a preview as a complete list.

## Verify the limits

Of 69 scenarios, 53 require refusal, 8 return verified rows, 6 are legitimately empty and 2 expose a wrong result that passes every embedded check. Try `python lab.py demo D30` for swapped identities and `python lab.py demo D31` for a deliberately incorrect deadline operator. The tests name these as known limitations. A passing test reproduces the defect and displays the independently expected result.

```sh
python lab.py check --json > observations.json
python -m unittest discover -s tests -v
python -m pip install -r requirements-polars.txt
python check_polars.py
```

The optional Polars runner changes five input frames and uses Arrow to take them through the same SQL contracts. See [the contributor guide](CONTRIBUTING.md) to add a failure mode. See [the original performance experiment](experiments/parcel/PERFORMANCE.md) for a comparison of EXCEPT, EXCEPT ALL, NOT EXISTS, anti joins and grouped reconciliation. Those measurements apply to the smaller parcel experiment only.

## Licence

A licence has not yet been selected.
