"""Generate a synthetic estate, run the SQL reports and check the independent cases."""

import argparse
import json
import sys
import tomllib
from collections import Counter
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
REPORTS = {
    "dispatch": "Which parcels missed their handover?",
    "billing": "What posted gross revenue can we certify?",
    "stock": "Which items are short?",
    "pricing": "Which orders differed from the price known at close?",
}
MARKER = "REFUSED | "


def sql(name):
    return (ROOT / "sql" / (name + ".sql")).read_text(encoding="utf-8").strip().removesuffix(";")


def load_cases():
    cases = {}
    for domain in REPORTS:
        path = ROOT / "cases" / f"{domain}.toml"
        for key, case in tomllib.loads(path.read_text(encoding="utf-8")).items():
            if key in cases or ("rows" in case) == ("refuse" in case):
                raise ValueError(f"{key} must be unique and specify rows or refusal")
            if not case.get("problem") or not case.get("check") or case.get("refuse") == []:
                raise ValueError(f"{key} needs a problem, a check and a meaningful expectation")
            if "truth" in case and ("rows" not in case or case["truth"] == case["rows"]):
                raise ValueError(f"{key} needs distinct observed and independently correct rows")
            cases[key] = dict(case, domain=domain)
    return cases


def generate(con, parcels=3):
    if not 0 <= parcels <= 10_000_000:
        raise ValueError("Choose 0 to 10,000,000 parcels")
    con.execute("SET TimeZone='UTC'")
    con.execute(f"SET VARIABLE parcels = {int(parcels)}")
    con.execute(sql("estate"))
    con.execute(sql("contracts"))


def build(path, parcels, *, case=None):
    """Build privately then link into place without replacing an existing file."""
    import os
    from tempfile import TemporaryDirectory

    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a new path. {path} already exists.")
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "estate.duckdb"
        with duckdb.connect(str(staged)) as con:
            if case and "replace" in case:
                raise ValueError("This case changes the SQL itself. Use demo instead.")
            generate(con, case.get("parcels", 3) if case else parcels)
            if case and case.get("inject"):
                con.execute(case["inject"])
        os.link(staged, path)


def materialise(con, query, *, limit=10):
    """Fail closed. Each invocation gets its own private result table."""
    from uuid import uuid4

    table = "r_" + uuid4().hex
    try:
        con.execute(f"CREATE TEMP TABLE {table} AS\n" + query)
    except duckdb.InvalidInputException as exc:
        # Execution errors and contract violations are separate outcomes.
        if MARKER not in str(exc):
            raise
        if con.execute(
            "SELECT count(*) FROM duckdb_tables() WHERE table_name=?", [table]
        ).fetchone()[0]:
            raise RuntimeError("A refused statement left a table behind") from exc
        detail = json.loads(str(exc).split(MARKER, 1)[1])
        if not detail.get("sample") or detail["total"] < len(detail["sample"]):
            raise RuntimeError("Incomplete refusal diagnostics") from exc
        return {"status": "REFUSED", "rows": None, "issues": detail}
    try:
        count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        # Only the display is limited, never the statement under test.
        cursor = con.execute(f"SELECT * FROM {table} ORDER BY ALL LIMIT ?", [limit])
        names = [col[0] for col in cursor.description]
        data = [list(row) for row in cursor.fetchall()]
        return {
            "status": "ROWS" if count else "EMPTY",
            "count": count,
            "columns": names,
            "rows": data,
        }
    finally:
        con.execute(f"DROP TABLE {table}")


def run_case(case):
    domain = case["domain"]
    with duckdb.connect(config={"threads": 2}) as con:
        generate(con, case.get("parcels", 3))
        if case.get("inject"):
            con.execute(case["inject"])
        ordinary = materialise(con, sql(f"{domain}/plain"))
        query = sql(f"{domain}/checked")
        if "replace" in case:
            old, new = case["replace"]
            if query.count(old) != 1:
                raise ValueError("Expected a single mutation site")
            query = query.replace(old, new)
        return ordinary, materialise(con, query)


def verify(case, plain, checked):
    if "plain" in case:
        compare_rows(plain, case["plain"])
    if "refuse" in case:
        if checked["status"] != "REFUSED" or checked["rows"] is not None:
            raise AssertionError(f"expected refusal, received {checked}")
        issues = checked["issues"]
        pairs = [
            row["code"] + "/" + ("<null>" if row["id"] is None else row["id"])
            for row in issues["sample"]
        ]
        if issues["total"] != len(case["refuse"]) or sorted(pairs) != sorted(case["refuse"]):
            raise AssertionError(f"expected {case['refuse']}, received {issues}")
    else:
        compare_rows(checked, case["rows"])
        if "truth" in case and checked["rows"] == case["truth"]:
            raise AssertionError("Revisit this known limitation")


def compare_rows(outcome, expected):
    status = "ROWS" if expected else "EMPTY"
    if (
        outcome["status"] != status
        or outcome.get("count") != len(expected)
        or outcome["rows"] != expected
    ):
        raise AssertionError(f"expected {expected}, received {outcome}")


def kind(case):
    if "truth" in case:
        return "LIMIT"
    if "refuse" in case:
        return "REFUSED"
    return "ROWS" if case["rows"] else "EMPTY"


def inventory(cases):
    counts = Counter(map(kind, cases.values()))
    lines = [
        "# Data quality inventory",
        "",
        (
            f"{len(cases)} executable cases · {counts['REFUSED']} refusals · "
            f"{counts['ROWS']} accepted results · {counts['EMPTY']} valid empty lists · "
            f"{counts['LIMIT']} known limitations"
        ),
        "",
        (
            "Run any case with `python lab.py demo D03`. Change the ID to explore a different failure. "
            "Each section links to its SQL and the exact input mutations. See [shared contracts](sql/contracts.sql) "
            "for key multiplicity, batch controls, freshness and the publication condition."
        ),
        "",
        (
            "**LIMIT** means the query accepted a wrong result. The test reproduces this failure and supplies "
            "the independently expected answer. A limit is never credited as a detection."
        ),
        "",
    ]
    for report, question in REPORTS.items():
        lines.extend(
            [
                f"## {report.capitalize()} · {question}",
                "",
                (
                    f"[Ordinary SQL](sql/{report}/plain.sql) · [Checked SQL](sql/{report}/checked.sql) · "
                    f"[Fixtures and expected outcomes](cases/{report}.toml)"
                ),
                "",
                "| ID | Situation | What to check | Expected |",
                "| --- | --- | --- | --- |",
            ]
        )
        for key, case in cases.items():
            if case["domain"] == report:
                lines.append(f"| {key} | {case['problem']} | {case['check']} | {kind(case)} |")
        lines.append("")
    lines.append("Generated from the case files with `python lab.py inventory --write`.")
    return "\n".join(lines) + "\n"


def main():
    cases = load_cases()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    demo = commands.add_parser("demo", help="compare two queries on one isolated case")
    demo.add_argument("case", choices=cases, nargs="?", default="D03")
    init = commands.add_parser("build", help="create a new DuckDB file")
    init.add_argument("path", type=Path)
    options = init.add_mutually_exclusive_group()
    options.add_argument("--parcels", type=int, default=3)
    options.add_argument("--case", choices=cases, help="persist an isolated data fixture")
    report = commands.add_parser(
        "report", help="run a complete checked statement on a generated database"
    )
    report.add_argument("domain", choices=REPORTS)
    report.add_argument("path", type=Path)
    check = commands.add_parser("check", help="verify all cases and the published inventory")
    check.add_argument("--json", action="store_true")
    inv = commands.add_parser("inventory", help="render the inventory")
    inv.add_argument("--write", action="store_true")
    args = parser.parse_args()
    target = ROOT / "INVENTORY.md"
    if args.cmd == "inventory":
        if args.write:
            target.write_text(inventory(cases), encoding="utf-8")
        else:
            print(inventory(cases), end="")
    elif args.cmd == "build":
        build(args.path, args.parcels, case=cases.get(args.case))
        scope = f"case {args.case}" if args.case else f"{args.parcels:,} parcels"
        print(f"Created {args.path} with {scope}.")
    elif args.cmd == "report":
        with duckdb.connect(str(args.path), read_only=True) as con:
            result = materialise(con, sql(args.domain + "/checked"))
        print(json.dumps(result, indent=2))
        return 2 if result["status"] == "REFUSED" else 0
    elif args.cmd == "demo":
        case = cases[args.case]
        plain, checked = run_case(case)
        verify(case, plain, checked)
        print(
            json.dumps(
                {
                    "case": args.case,
                    "problem": case["problem"],
                    "check": case["check"],
                    "plain": plain,
                    "checked": checked,
                    "test": kind(case),
                    **({"independent_truth": case["truth"]} if "truth" in case else {}),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.cmd == "check":
        failures = []
        observations = {}
        for key, case in cases.items():
            try:
                plain, checked = run_case(case)
                verify(case, plain, checked)
                observations[key] = {"expected": kind(case), "plain": plain, "checked": checked}
            except (AssertionError, duckdb.Error, RuntimeError, ValueError, OSError) as exc:
                failures.append(f"{key} {exc}")
        if not target.exists() or inventory(cases) != target.read_text(encoding="utf-8"):
            failures.append("Refresh INVENTORY.md with python lab.py inventory --write")
        counts = Counter(r["expected"] for r in observations.values())
        if args.json:
            print(
                json.dumps(
                    {
                        "duckdb": duckdb.__version__,
                        "counts": counts,
                        "cases": observations,
                        "failures": failures,
                    },
                    allow_nan=False,
                    indent=2,
                )
            )
        else:
            print(
                f"DuckDB {duckdb.__version__} · {len(observations)}/{len(cases)} cases verified · {dict(counts)}"
            )
            for failure in failures:
                print(failure, file=sys.stderr)
        return int(bool(failures))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (duckdb.Error, OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"status": "ERROR", "message": str(error)}), file=sys.stderr)
        sys.exit(1)
