"""Small local cost comparison, for the DuckDB version in requirements.txt only."""
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import duckdb
from run import CONVENTIONAL, CHECKED, require

N = 100_000
RUNS = 9
QUERIES = {"conventional": CONVENTIONAL.removesuffix("ORDER BY m.parcel_id"),
           "checked": CHECKED}

def batch(n=N, threads=1):
    c = duckdb.connect(config={"threads": threads})
    c.execute(f"""
        CREATE TABLE batch_control AS
        SELECT TRUE AS is_closed, {n} AS parcel_count, {n * 12000}::BIGINT AS total_cents;
        CREATE TABLE manifest AS
        SELECT 'P' || i AS parcel_id, IF(i % 3 = 0, 'N', 'S') AS depot_id,
               12000::BIGINT AS declared_cents, TIMESTAMPTZ '2026-06-15 17:00:00+02' AS cutoff_at
        FROM range({n}) t(i);
        CREATE TABLE receipts AS
        SELECT 'P' || i AS parcel_id, IF(i % 100 = 0, TIMESTAMPTZ '2026-06-15 17:07:00+02',
                                         TIMESTAMPTZ '2026-06-15 16:50:00+02') AS accepted_at
        FROM range({n}) t(i);
        CREATE TABLE depots AS
        SELECT * FROM (VALUES ('N', 'North'), ('S', 'South')) d(depot_id, depot_name);
    """)
    return c

def statement(name):
    return "CREATE TEMP TABLE result AS\n" + QUERIES[name]

def profile(name):
    with TemporaryDirectory() as tmp, batch() as c:
        path = Path(tmp) / "profile.json"
        c.execute("SET profiling_coverage='ALL'; SET enable_profiling='json';")
        c.execute("SET profiling_output='" + path.as_posix().replace("'", "''") + "'")
        c.execute(statement(name)).fetchall()
        metrics = json.loads(path.read_text(encoding="utf-8"))["system"]
        return metrics["peak_buffer_memory"] / 2**20, metrics["peak_temp_dir_size"] / 2**20

if __name__ == "__main__":
    print(f"DuckDB {duckdb.__version__}, one thread, in-memory tables, {N:,} parcels, 1% late.")
    print("Both statements materialise a new table without a final sort.")
    print("One warm-up each. Nine timed pairs, alternating which runs first.")
    times = {key: [] for key in QUERIES}
    with batch() as c:
        reference = None
        for trial in range(RUNS + 1):
            order = list(QUERIES)
            if trial % 2:
                order.reverse()
            for name in order:
                sql = statement(name)
                start = perf_counter()
                c.execute(sql).fetchall()
                elapsed = (perf_counter() - start) * 1000
                rows = c.sql("SELECT * FROM result ORDER BY parcel_id").fetchall()
                require(len(rows) == N // 100, "Unexpected number of late parcels")
                if reference is None:
                    reference = rows
                require(reference == rows, "Reports differ")
                c.execute("DROP TABLE result")
                if trial:
                    times[name].append(elapsed)
    print("Every report matched. Timings exclude fixture creation, result comparison and cleanup.")
    print("Buffer and temporary directory peaks are separate profiles on fresh databases, in MiB.")
    for name in QUERIES:
        buffer, temp = profile(name)
        print(f"{name:13} median {median(times[name]):.2f} ms, peak buffer {buffer:.2f} MiB, peak temporary directory {temp:.2f} MiB")
        print("  All measured times in ms", ", ".join(f"{n:.2f}" for n in times[name]))
    print("These figures describe this test only. The baseline performs no equivalent validation.")
