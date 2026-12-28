"""Interleaved DuckDB 2.0.1 comparison. Prints CSV to stdout. No persistent database."""
from collections import Counter
import csv
import json
from pathlib import Path
import random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import duckdb
from measure import batch
from variants import VARIANTS, METHODS, difference
from run import require

def operators(node):
    yield node
    for child in node.get("children", []):
        yield from operators(child)

def prepare(n, threads, scope):
    c = batch(n, threads)
    if scope == "missing_only":
        # Left and right keys are unique and non-null in this specific workload.
        c.execute("DELETE FROM receipts WHERE CAST(substr(parcel_id,2) AS BIGINT) % 100 = 0")
    return c

def statement(query):
    return "CREATE TEMP TABLE candidate AS\n" + query

def profile(n, threads, scope, query):
    with TemporaryDirectory() as tmp, prepare(n, threads, scope) as c:
        path = Path(tmp) / "query.json"
        c.execute("SET profiling_coverage='ALL'; SET enable_profiling='json';")
        c.execute("SET profiling_output='" + path.as_posix().replace("'", "''") + "'")
        c.execute(statement(query)).fetchall()
        data = json.loads(path.read_text(encoding="utf-8"))
        metrics = data["system"]
        ops = list(operators(data["operator"][0]))
        counts = Counter(op["name"] for op in ops)
        anti = sum('ANTI' in op["extra_info"].get("Join Type", "") for op in ops)
        return (round(metrics["peak_buffer_memory"] / 2**20, 2),
                round(metrics["peak_temp_dir_size"] / 2**20, 2),
                counts["HASH_GROUP_BY"], counts["HASH_JOIN"], anti, counts["WINDOW"])

def run(scope, n, threads, queries, rounds=9):
    names = list(queries)
    ms = {k: [] for k in names}
    rng = random.Random(72)
    with prepare(n, threads, scope) as c:
        reference = None
        for trial in range(rounds + 1):
            rng.shuffle(names)
            for name in names:
                sql = statement(queries[name])
                start = perf_counter()
                c.execute(sql).fetchall()
                elapsed = (perf_counter() - start) * 1000
                rows = c.sql("SELECT * FROM candidate ORDER BY parcel_id").fetchall()
                require(len(rows) == n // 100, f"Unexpected size in {name}")
                if reference is None:
                    reference = rows
                require(reference == rows, f"{name} produced a different result")
                c.execute("DROP TABLE candidate")
                if trial:
                    ms[name].append(elapsed)
    for name in queries:
        times = ms[name]
        extra = profile(n, threads, scope, queries[name])
        yield [scope, n, threads, name, round(median(times), 2), *extra,
               " ".join(f"{x:.2f}" for x in times)]

if __name__ == "__main__":
    if not duckdb.__version__.startswith("2.0."):
        raise RuntimeError("Use the pinned DuckDB 2.0 version for this profiler.")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["scope", "parcels", "threads", "method", "median_ms", "peak_buffer_MiB",
                     "peak_temp_MiB", "hash_group_bys", "hash_joins", "anti_joins",
                     "windows", "individual_ms"])
    # The first experiment asks for missing IDs only. The second runs the whole report.
    # The unchecked timing is only a reference. It intentionally lacks the controls.
    membership = {name: difference(method,"manifest","receipts") for name,method in METHODS.items()}
    for scope, queries, sizes in [
        ("missing_only", membership, [(100000,1),(1000000,4)]),
        ("full_report", VARIANTS, [(100000,1),(100000,4),(1000000,4),(1000000,1)]),
    ]:
        for n, threads in sizes:
            print("Comparing", scope, n, threads, file=sys.stderr, flush=True)
            for row in run(scope, n, threads, queries):
                writer.writerow(row)
                sys.stdout.flush()
