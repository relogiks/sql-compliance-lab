"""Reproduce the parcel example and verify its boundaries. No files or services are updated."""
from pathlib import Path
import platform
import duckdb
import polars as pl
import pyarrow

HERE = Path(__file__).resolve().parent
def sql(name):
    return (HERE / (name + ".sql")).read_text(encoding="utf-8").strip().removesuffix(";")

FIXTURES, CONVENTIONAL, CHECKED = map(sql, ("fixtures", "conventional", "checked"))
LATE = [("P102", "South", 12000)]
INSERT_EXTRA = "INSERT INTO depots VALUES ('S','South II')"
BAD_PAIR = "DUPLICATE_RECEIPT [P101], MISSING_RECEIPT [P102]"
# Each expected outcome is authored independently. Lists mean success, including [].
# A string names the required diagnostics. A missing table alone is insufficient.
CASES = [
    ("late",                "original", "", LATE),
    ("on_time",             "timely",   "", []),
    ("substitution",        "double",   "", BAD_PAIR),
    ("missing_late",        "missing",  "", "MISSING_RECEIPT [P102]"),
    ("duplicate_late",      "dupe",     "", "DUPLICATE_RECEIPT [P102]"),
    ("missing_other",       "partial",  "", "MISSING_RECEIPT [P103]"),
    ("no_receipts",         "none",     "", "MISSING_RECEIPT [P101], MISSING_RECEIPT [P102], MISSING_RECEIPT [P103]"),
    ("null_time",           "null",     "", "BAD_RECEIPT [P102]"),
    ("unexpected_key",      "extra",    "", "UNEXPECTED_RECEIPT [P104]"),
    ("wrong_value",         "original", "UPDATE manifest SET declared_cents=-12000 WHERE parcel_id='P102'",
     "BAD_MANIFEST_ROW [P102], BATCH_NOT_CONFIRMED [<batch>]"),
    ("duplicate_depot",     "original", INSERT_EXTRA, "JOIN_MULTIPLIED [P102]"),
    ("missing_depot",       "original", "DELETE FROM depots WHERE depot_id='S'", "DEPOT_MISSING [P102]"),
    ("blank_depot",         "original", "UPDATE depots SET depot_name=' ' WHERE depot_id='S'", "BAD_ENRICHMENT [P102]"),
    ("irrelevant_depot",    "original", "DELETE FROM depots WHERE depot_id='N'", LATE),
    ("missing_control",     "timely",   "DELETE FROM batch_control", "BATCH_NOT_CONFIRMED [<batch>]"),
    ("open_batch",          "timely",   "UPDATE batch_control SET is_closed=FALSE", "BATCH_NOT_CONFIRMED [<batch>]"),
    ("confirmed_zero",      "none",     "DELETE FROM manifest; UPDATE batch_control SET parcel_count=0, total_cents=0", []),
    ("lost_both_inputs",    "none",     "DELETE FROM manifest", "BATCH_NOT_CONFIRMED [<batch>]"),
    ("duplicate_manifest",  "original", "INSERT INTO manifest SELECT * FROM manifest WHERE parcel_id='P102'",
     "BATCH_NOT_CONFIRMED [<batch>], DUPLICATE_MANIFEST_KEY [P102]"),
]

def require(ok, message):
    if not ok:
        raise AssertionError(message)

def carrier_feed(frame, variant):
    """Polars simulates defects in the exported receipt snapshot. No report rules here."""
    key = pl.col("parcel_id")
    time = pl.col("accepted_at")
    a = frame.filter(key == "P101")
    b = frame.filter(key == "P102")
    if variant == "original":
        return frame
    if variant == "timely":
        return frame.with_columns(pl.when(key == "P102").then(time - pl.duration(minutes=10))
                                  .otherwise(time).alias("accepted_at"))
    if variant == "double":
        return pl.concat([frame.filter(key != "P102"), a])
    if variant == "missing":
        return frame.filter(key != "P102")
    if variant == "dupe":
        return pl.concat([frame, b])
    if variant == "partial":
        return frame.filter(key != "P103")
    if variant == "none":
        return frame.clear()
    if variant == "null":
        return frame.with_columns(pl.when(key == "P102").then(None).otherwise(time).alias("accepted_at"))
    if variant == "extra":
        return pl.concat([frame, a.with_columns(pl.lit("P104").alias("parcel_id"))])
    if variant == "swap":
        return frame.with_columns(key.replace({"P101": "P102", "P102": "P101"}))
    raise ValueError(variant)

def setup(c, variant, edit=""):
    c.execute("SET TimeZone='UTC'")
    c.execute(FIXTURES)
    frame = carrier_feed(c.sql("SELECT * FROM receipts").pl(), variant)
    c.register("incoming_feed", frame)
    # Pin a snapshot inside this run, including for the empty, typed frame.
    c.execute("CREATE OR REPLACE TEMP TABLE receipts AS SELECT * FROM incoming_feed")
    c.unregister("incoming_feed")
    if edit:
        c.execute(edit)

def execute_report(c, definition):
    """Generic host. One whole statement, one fresh target, no fallback on failure."""
    try:
        c.execute("CREATE TEMP TABLE approved AS\n" + definition)
    except duckdb.InvalidInputException as exc:
        # Only the test harness handles known refusals. Unexpected failures propagate.
        if "REFUSED | " not in str(exc):
            raise
        count = c.sql("SELECT count(*) FROM duckdb_tables() WHERE table_name='approved'").fetchall()[0][0]
        require(count == 0, "Failed statement left a table")
        return str(exc).split("REFUSED | ", 1)[1]
    return c.sql("SELECT * FROM approved ORDER BY parcel_id").pl().rows()

def label(out):
    if isinstance(out, str):
        return "REFUSED   " + out
    return ", ".join(f"{p}/{d}/{v/100:.2f}" for p, d, v in out) or "empty"

def test_case(name, variant, edit, expected):
    with duckdb.connect(config={"threads": 2}) as c:
        setup(c, variant, edit)
        joined = c.sql("""SELECT count(*), coalesce(sum(declared_cents),0)
                          FROM manifest JOIN receipts USING (parcel_id)""").fetchall()[0]
        before = c.sql(CONVENTIONAL).fetchall()
        after = execute_report(c, CHECKED)
        require(after == expected, f"{name}: expected {expected!r}, got {after!r}")
        if name in ("late", "on_time", "substitution"):
            require(joined == (3, 50000), f"{name}: control totals changed")
            require(before == (LATE if name == "late" else []), f"{name}: baseline changed")
        if name == "duplicate_depot":
            require(len(before) == 2, "multiplication not reproduced")
        if name == "missing_other":
            require(before == LATE, "missing receipt should coexist with a known late handover")
        print(f"{name:21} {joined[0]:>3}  {joined[1]/100:>7.2f}  {label(before):43}  {label(after)}")

def challenge():
    # These are deliberate counterexamples. A passing run REPRODUCES the blind spots.
    original_rule = "r.accepted_at > m.cutoff_at"
    require(CHECKED.count(original_rule) == 1, "The mutation target changed")
    changed = CHECKED.replace(original_rule, "r.accepted_at >= m.cutoff_at")
    for title, variant, query, expected in [
        ("Swap two actual receipt IDs", "swap", CHECKED, [("P101", "North", 12000)]),
        ("Change > to >= at the deadline", "original", changed, LATE + [("P103", "North", 26000)]),
    ]:
        with duckdb.connect(config={"threads": 2}) as c:
            setup(c, variant)
            result = execute_report(c, query)
            require(result == expected and result != LATE, "Reassess counterexample " + title)
            print(f"{title} -> accepted {label(result)}. Independent fixture expects {label(LATE)}.")

def probes():
    with duckdb.connect(config={"threads": 2}) as c:
        setup(c, "double")
        for title, query, expected in [
            ("Unused CTE", "WITH v AS (SELECT error('unused')) SELECT 1", [(1,)]),
            ("Unused MATERIALIZED CTE", "WITH v AS MATERIALIZED (SELECT error('unused')) SELECT 1", [(1,)]),
            ("Error projected on no rows", "SELECT error('empty') FROM receipts WHERE FALSE", []),
            ("COUNT(*) over an unused expression", "SELECT count(*) FROM (SELECT error('bad') FROM receipts)", [(3,)]),
            ("LIMIT 0 over the faulty batch", "SELECT * FROM (" + CHECKED + ") q LIMIT 0", []),
            ("NaN >= 0, isfinite(NaN), NULL < 0", "SELECT 'NaN'::DOUBLE >= 0, isfinite('NaN'::DOUBLE), NULL < 0", [(True, False, None)]),
        ]:
            result = c.sql(query).fetchall()
            require(result == expected, f"{title}: observed {result!r}")
            print(title, "->", result)

if __name__ == "__main__":
    print(f"Python {platform.python_version()}, DuckDB {duckdb.__version__}, Polars {pl.__version__}, PyArrow {pyarrow.__version__}")
    print("Fixture               Rows      EUR  Conventional result                          Checked result")
    for case in CASES:
        test_case(*case)
    print(f"\n{len(CASES)} expected decisions verified. Two deliberate blind spots follow.")
    challenge()
    print("\nExecution probes, separate from the business example")
    probes()
    print("All expected observations reproduced.")
