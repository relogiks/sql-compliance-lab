"""Small-fault regression suite for the alternative SQL implementations."""
import duckdb
from pathlib import Path
from run import CASES, LATE, require, setup, execute_report
from variants import VARIANTS, swap

EXTRA = [
    ("same_duplicate_on_both_sides", "dupe",
     "INSERT INTO manifest SELECT * FROM manifest WHERE parcel_id='P102'",
     "BATCH_NOT_CONFIRMED [<batch>], DUPLICATE_MANIFEST_KEY [P102], DUPLICATE_RECEIPT [P102]"),
    ("null_id_both", "original",
     "UPDATE manifest SET parcel_id=NULL WHERE parcel_id='P101'; UPDATE receipts SET parcel_id=NULL WHERE parcel_id='P101'",
     "BAD_MANIFEST_ROW [?], BAD_RECEIPT [?], MISSING_RECEIPT [?], UNEXPECTED_RECEIPT [?]"),
    ("blank_id_both", "original",
     "UPDATE manifest SET parcel_id=' ' WHERE parcel_id='P101'; UPDATE receipts SET parcel_id=' ' WHERE parcel_id='P101'",
     "BAD_MANIFEST_ROW [ ], BAD_RECEIPT [ ]"),
    ("duplicate_unknown", "extra", "INSERT INTO receipts SELECT * FROM receipts WHERE parcel_id='P104'",
     "DUPLICATE_RECEIPT [P104], UNEXPECTED_RECEIPT [P104]"),
    ("duplicate_missing", "missing", "INSERT INTO manifest SELECT * FROM manifest WHERE parcel_id='P102'",
     "BATCH_NOT_CONFIRMED [<batch>], DUPLICATE_MANIFEST_KEY [P102], MISSING_RECEIPT [P102]"),
    ("null_header", "original", "UPDATE batch_control SET is_closed = NULL", "BATCH_NOT_CONFIRMED [<batch>]"),
    ("non_finite_timestamp", "original", "UPDATE receipts SET accepted_at = 'infinity' WHERE parcel_id='P102'", "BAD_RECEIPT [P102]"),
    ("many_to_many", "dupe",
     "INSERT INTO manifest SELECT * FROM manifest WHERE parcel_id='P102'; INSERT INTO depots VALUES ('S','South II')",
     "BATCH_NOT_CONFIRMED [<batch>], DUPLICATE_MANIFEST_KEY [P102], DUPLICATE_RECEIPT [P102]"),
]

def differences():
    for label, variant, edit, expected in [
        ("substitution", "double", "", [["P102"], [], ["P102"], ["P101"]]),
        ("both duplicate P102", "dupe", EXTRA[0][2], [[], [], [], []]),
    ]:
        with duckdb.connect() as source:
            setup(source, variant, edit)
            print(label)
            for i, method in enumerate(["EXCEPT","EXCEPT ALL"]):
                for j, (left, right) in enumerate([("manifest","receipts"), ("receipts","manifest")]):
                    q = f"SELECT parcel_id FROM {left} {method} SELECT parcel_id FROM {right}"
                    actual = sorted(r[0] for r in source.sql(q).fetchall())
                    require(actual == expected[2*i+j], q)
                    print(" ", q, "->", actual)

def verify(name, query):
    for case, variant, edit, expected in CASES + EXTRA:
        with duckdb.connect(config={"threads": 2}) as c:
            setup(c, variant, edit)
            observed = execute_report(c, query)
            require(observed == expected, f"{name}, {case} -> {observed!r} vs {expected!r}")
            if case == "substitution":
                preview = c.sql("SELECT * FROM (" + query + ") x LIMIT 0").fetchall()
                require(preview == [], "Preview behaviour has changed")
    for variant, sql, outcome in [
        ("swap", query, [("P101", "North", 12000)]),
        ("original", swap(query,"r.accepted_at > m.cutoff_at","r.accepted_at >= m.cutoff_at"),
         LATE + [("P103", "North", 26000)]),
    ]:
        with duckdb.connect(config={"threads": 2}) as c:
            setup(c, variant)
            require(execute_report(c,sql) == outcome, "A known limitation changed")
    print(f"{name} -> {len(CASES)+len(EXTRA)} decisions, exact diagnostics and successful rows verified. Both blind spots and LIMIT 0 reproduced.")

if __name__ == "__main__":
    print(f"DuckDB {duckdb.__version__}")
    differences()
    for name, query in VARIANTS.items():
        if name != "unchecked":
            verify(name, query)
            copy = Path(__file__).parent / "queries" / (name + ".sql")
            if copy.exists():
                require(copy.read_text(encoding="utf-8").strip().removesuffix(";") == query,
                        "Generated query differs from the included copy")
