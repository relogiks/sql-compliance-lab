# DuckDB performance and the MINUS question

## What does each operator prove?

These three alternatives answer the same *membership* question when IDs on the left are unique and both sides have non-null IDs. The first is DuckDB's spelling of the operation often called MINUS. DuckDB 2.0.1 rejected the literal MINUS syntax in a separate parser probe.

```sql
SELECT parcel_id FROM manifest
EXCEPT
SELECT parcel_id FROM receipts;

SELECT m.parcel_id
FROM manifest m
WHERE NOT EXISTS (
    SELECT 1 FROM receipts r WHERE r.parcel_id = m.parcel_id
);

SELECT m.parcel_id
FROM manifest m ANTI JOIN receipts r USING (parcel_id);
```

With duplicate keys, these formulations can mean different things. EXCEPT collapses duplicates. A correlated NOT EXISTS or an anti join keeps every unmatched left row. EXCEPT ALL subtracts the number of copies on the right from the number on the left, down to zero. Set operations can match NULLs to one another, whereas ordinary equality joins do not. The full report rejects NULL IDs explicitly.

| Raw inputs | Manifest EXCEPT receipts | Receipts EXCEPT manifest | Manifest EXCEPT ALL receipts | Receipts EXCEPT ALL manifest |
| --- | --- | --- | --- | --- |
| P102 missing, P101 duplicated in receipts | P102 | Empty | P102 | P101 |
| P102 duplicated in both inputs | Empty | Empty | Empty | Empty |

**Equal multiplicities can still violate a one-per-parcel rule.** If the manifest is independently guaranteed to contain each required ID exactly once, two-way EXCEPT ALL is a useful exact comparison of occurrences. Where both inputs need checking, directly count each side. Missing, unexpected and duplicate keys then have distinct diagnoses.

## What the profiler saw

The raw membership test asks for the missing 1% of IDs. Its inputs have unique, non-null keys. On the million-parcel test at four threads, the medians were 48.99 ms for EXCEPT, 50.01 ms for NOT EXISTS, 57.06 ms for the explicit anti join and 120.38 ms for EXCEPT ALL. At 100,000 parcels on one thread the first three were within half a millisecond of one another. There is too little evidence here to rank those three generally.

DuckDB converted the correlated NOT EXISTS into a hash anti join. The EXCEPT plan also used an anti join and included grouping for distinctness. EXCEPT ALL included two window operators. The counts in the CSV come from separate JSON profiles. They describe the plans for these queries on this version.

## What the complete report costs

The original query counts each side, full-joins those counts and joins the coverage result back into the calculation. The NOT EXISTS clauses in the original statement are uncorrelated checks on the batch control and the combined violations. Replacing those with a key difference would answer a different question.

The four alternative membership methods below work on per-side key summaries in both directions. Each retains independent duplicate checks and the same value checks, deadline logic, output reconciliation and publication condition. This makes their outcomes comparable even on dirty inputs. EXCEPT ALL is redundant on grouped keys, which is why the raw test above is reported separately.

| Complete report | 100k, 1 thread | 100k, 4 threads | 1M, 1 thread | 1M, 4 threads | Peak buffer at 1M, 4 threads |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unchecked reference | 12.46 ms | 12.44 ms | 134.80 ms | 63.21 ms | 128.73 MiB |
| Original checked query | 59.01 ms | 33.08 ms | 791.14 ms | 287.47 ms | 368.96 MiB |
| Input CTE hints only | 58.85 ms | 38.59 ms | 709.76 ms | 276.70 ms | 291.1 MiB |
| Hints and simpler blank-ID test | 49.62 ms | 38.69 ms | 618.00 ms | 242.68 ms | 290.18 MiB |
| EXCEPT | 47.13 ms | 29.68 ms | 654.49 ms | 210.64 ms | 310.08 MiB |
| EXCEPT ALL | 90.17 ms | 57.49 ms | 1081.75 ms | 411.11 ms | 394.29 MiB |
| Correlated NOT EXISTS | 45.46 ms | 29.07 ms | 524.42 ms | 201.17 ms | 226.07 MiB |
| Explicit ANTI JOIN | 45.23 ms | 28.94 ms | 552.59 ms | 206.59 ms | 229.8 MiB |
| One per-key aggregation for coverage | 38.72 ms | 25.04 ms | 445.91 ms | 137.04 ms | 181.49 MiB |

### The rewrite I would keep

The fastest checked version across these four configurations kept each source occurrence, counted both sources in a single grouping and carried only exceptions into the subsequent anti join. This is the coverage part of the runnable query.

```sql
SELECT parcel_id, count(m) AS manifest_n, count(r) AS receipt_n
FROM (
    SELECT parcel_id, 1 AS m, NULL AS r FROM manifest
    UNION ALL
    SELECT parcel_id, NULL AS m, 1 AS r FROM receipts
) occurrences
GROUP BY parcel_id, (parcel_id IS NULL AND m IS NULL)
HAVING count(m) <> 1 OR count(r) <> 1;
```

The second grouping expression keeps NULL IDs from opposite sources apart. The source markers let us count a receipt even if its timestamp is missing. Bad keys stay in the issue list and block publication. Filtering them out of the calculation alone would turn a control failure into a misleadingly tidy report.

At one million parcels with four threads, elapsed time fell 52.3% and peak DuckDB buffer usage fell 50.8% relative to the original checked report. The faster version also uses NOT MATERIALIZED hints on two cheap local input projections and a simpler blank-key predicate. Isolating these changes in the first two intermediate variants shows why attributing the entire gain to one operator would overstate the evidence. Hints alone sometimes slowed the query. They can repeat expensive external reads. The unchecked query still cost substantially less.

### Method and limitations

DuckDB 2.0.1 in an isolated Python 3.12 environment. Clean in-memory data, short string keys, fixed values, two depots, 1% late. Each variant creates a fresh table. One warm-up, then nine timed executions per method in shuffled order. Every result was sorted and compared after timing. Peak buffer usage came from a separate run per method on a fresh database and excludes some process memory. No temporary disk use was observed. The earlier two-query run used a separate timing sequence. Compare numbers within a run.

The regression suite separately checked 27 decisions for each of the eight checked versions on DuckDB 1.4.5, 1.5.6 and 2.0.1 with Polars 2.2.0. All matched the expected results or exact refusal messages. On each version, two incorrect results still passed the internal checks. Logical equivalence for all possible inputs remains unproven.

For a real workload I would next measure skew, a high error rate, long identifiers and data read from Parquet. Select the necessary columns and partitions early while keeping the full evidence for the requested period. Run the same tests at the actual concurrency and memory budget. A shared, validated upstream snapshot may avoid repeated checks across reports. Its version, coverage and freshness must match the downstream question.

DuckDB references cover [set operations](https://duckdb.org/docs/2.0/sql/query_syntax/setops), [automatic anti joins](https://duckdb.org/docs/2.0/sql/expressions/subqueries), [query profiling](https://duckdb.org/docs/2.0/dev/profiling), [CTE materialisation](https://duckdb.org/docs/2.0/sql/query_syntax/with) and [Parquet pushdown](https://duckdb.org/docs/2.0/data/parquet/overview).
