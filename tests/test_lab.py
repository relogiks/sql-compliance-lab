"""Independent checks for execution, boundary semantics and reproducibility."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

import lab
from ai_example import evidence


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(config={"threads": 2})
        self.addCleanup(self.con.close)
        lab.generate(self.con)
        self.report = lab.sql("dispatch/checked")

    def test_control_totals_can_both_pass(self):
        aggregate = """SELECT count(*),sum(declared_cents) FROM shipping.manifest
                       JOIN carrier.receipts USING (id)"""
        for edit in ["SELECT 1", lab.load_cases()["D03"]["inject"]]:
            self.con.execute(edit)
            self.assertEqual(self.con.execute(aggregate).fetchone(), (3, 50000))
        self.assertEqual(self.con.execute(lab.sql("dispatch/plain")).fetchall(), [])
        self.assertEqual(lab.materialise(self.con, self.report)["status"], "REFUSED")

    def test_same_empty_plain_different_evidence(self):
        results = []
        for key in ("D02", "D03"):
            plain, checked = lab.run_case(lab.load_cases()[key])
            self.assertEqual(plain["rows"], [])
            results.append(evidence(checked))
        self.assertEqual(results[0]["answer"], {"late_parcel_ids": []})
        self.assertIsNone(results[1]["answer"])

    def test_no_stale_output_after_failure(self):
        self.assertEqual(lab.materialise(self.con, self.report)["count"], 1)
        self.con.execute("DELETE FROM carrier.receipts")
        self.assertIsNone(lab.materialise(self.con, self.report)["rows"])
        left = self.con.execute("SELECT table_name FROM duckdb_tables() WHERE temporary").fetchall()
        self.assertEqual(left, [])

    def test_errors_are_not_empty_or_business_refusals(self):
        for statement in ["SELECT error('engine test')", "SELECT * FROM absent_table"]:
            with self.assertRaises(duckdb.Error):
                lab.materialise(self.con, statement)
        self.assertIsNone(evidence({"status": "ERROR"})["answer"])

    def test_execution_shortcuts_are_not_guards(self):
        for query, answer in [
            ("WITH unused AS MATERIALIZED (SELECT error('bad')) SELECT 1", [(1,)]),
            ("SELECT error('bad') WHERE false", []),
            ("SELECT count(*) FROM (SELECT error('bad') FROM range(3))", [(3,)]),
        ]:
            self.assertEqual(self.con.execute(query).fetchall(), answer)
        self.con.execute("DELETE FROM carrier.receipts")
        self.assertEqual(
            self.con.execute(f"SELECT * FROM ({self.report}) t LIMIT 0").fetchall(), []
        )
        self.assertEqual(lab.materialise(self.con, self.report)["status"], "REFUSED")

    def test_except_and_except_all(self):
        self.con.execute(lab.load_cases()["D03"]["inject"])
        template = "SELECT id FROM carrier.receipts {} SELECT id FROM shipping.manifest"
        self.assertEqual(self.con.execute(template.format("EXCEPT")).fetchall(), [])
        self.assertEqual(self.con.execute(template.format("EXCEPT ALL")).fetchall(), [("P101",)])

    def test_utc_and_offset_equivalent(self):
        self.con.execute(
            "UPDATE carrier.receipts SET accepted_at=TIMESTAMPTZ '2026-06-15 17:00:00+02' WHERE id='P103'"
        )
        self.assertEqual(lab.materialise(self.con, self.report)["rows"], [["P102", "South", 12000]])

    def test_preview_must_not_look_complete(self):
        result = lab.materialise(self.con, self.report, limit=0)
        self.assertEqual(result["count"], 1)
        with self.assertRaises(ValueError):
            evidence(result)

    def test_sample_limit_does_not_change_total(self):
        self.con.execute(
            "INSERT INTO carrier.receipts SELECT 'Z'||i, as_of_time() FROM range(30) t(i)"
        )
        out = lab.materialise(self.con, self.report)
        self.assertEqual(out["issues"]["total"], 30)
        self.assertEqual(len(out["issues"]["sample"]), 10)

    def test_build_reopen_and_never_overwrite(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.duckdb"
            lab.build(path, 1000)
            with self.assertRaises(FileExistsError):
                lab.build(path, 3)
            with duckdb.connect(str(path), read_only=True) as db:
                self.assertEqual(lab.materialise(db, self.report)["count"], 10)
                self.assertEqual(
                    lab.materialise(db, lab.sql("billing/checked"))["rows"][0][1], 1000
                )
                for name in ("pricing", "stock"):
                    self.assertEqual(
                        lab.materialise(db, lab.sql(f"{name}/checked"))["status"], "EMPTY"
                    )

    def test_gate_is_required_for_empty_and_nonempty_candidates(self):
        for predicate in ("true", "false"):
            query = f"""WITH candidates AS (SELECT 'x' AS id WHERE {predicate}),
                violations AS (SELECT 'STOP' AS code, 'id' AS id)
                SELECT * FROM publish_report('candidates','violations')"""
            self.assertEqual(lab.materialise(self.con, query)["status"], "REFUSED")


if __name__ == "__main__":
    unittest.main()
