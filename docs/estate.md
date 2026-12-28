# The synthetic estate

The [generator](../sql/estate.sql) creates seven schemas in a single DuckDB database. Each file represents one isolated historical snapshot. All times are instants with explicit offsets. The operating day starts at midnight in the Netherlands on 15 June 2026 (22:00 UTC on 14 June). The reporting cut-off is 18:00 local, or 16:00 UTC. No test depends on today's clock.

| Schema | Relations | Grain and role |
| --- | --- | --- |
| control | seal, feeds, movement_ids | One batch total, one control per feed and one expected ID per movement |
| sales | orders | One line per parcel with an SKU, quantity, unit price, tax rate and order time |
| shipping | manifest, depots | One expected handover per ID, with depot names in a separate lookup |
| carrier | receipts | One final acceptance per parcel. Raw scan histories would require a different contract. |
| billing | invoices | One posted EUR invoice per order |
| stock | opening, movements, counts | Opening units and physical count by SKU, plus signed movements derived from event type |
| pricing | history | One version of a price per recording instant, with its own period of commercial validity |

The default batch contains P101, P102 and P103. Larger batches cycle through three SKUs and four quantities. One in every hundred rows, beginning at P102, is late. The order, shipment, receipt and invoice tables scale together. The price history and stocktake remain small reference fixtures. The opening stock exercise is a separate reconciliation for the same SKUs. The lab assumes a closed, pre-scoped batch. It cannot infer whether the producer selected every real-world record.

## What the evidence can establish

The generator creates control totals separately from the mutable staging tables before a case changes them. All synthetic inputs ultimately share one generator. In a live system the expected key register, close record and freshness watermark need a trustworthy source outside the extract under test. A watermark is a producer's assertion of data coverage. The lab requires a single closed record for B17 no more than 15 minutes behind the reporting cut-off and never ahead of it. An independent schedule monitor is still needed for a job that never executes.

For pricing, valid time determines which price applied when an order was placed. Recording time determines which revision could have been known at close. The report first selects the latest known version per price ID, retains ties for diagnosis, then joins on the half-open interval from valid_from up to valid_to. A gap or overlap blocks the answer. A valid difference between the listed and charged price is itself a reportable fact.

For billing, the example assumes one positive EUR line per invoice and rounds positive tax half up per line using integer cents. These are explicit example rules. For stock, an unknown physical count cannot establish shortage or sufficiency. A measured shortage is a legitimate result. The control register identifies missing movement documents. No check can reconstruct an omitted event if every supposedly independent source also omitted it.

## Execution

Read the [shared SQL](../sql/contracts.sql) alongside any report. The query compares key occurrences with UNION ALL, retains issue codes and IDs, computes a candidate result and checks its output. The publication macro suppresses candidates on violation. A second branch consumes the issues and raises a structured DuckDB error even when there are no candidates. Only the diagnostic sample is capped at ten. The total counts every issue.

DuckDB can inline CTEs, remove unused expressions or avoid work for a zero-row preview. A CTE name does not guarantee execution. The caller must materialise the complete statement against fixed inputs, inspect its outcome and only then expose data. The runner uses a unique temporary destination for each execution and checks for a leftover table on refusal. It implements no external database promotion or cross-system transaction.

| Outcome | Meaning | Exit code for `report` |
| --- | --- | --- |
| ROWS | Full report succeeded. Display may be a preview. | 0 |
| EMPTY | Full report succeeded with no matching rows. | 0 |
| REFUSED | The checks found a violation. No data rows are released. | 2 |
| ERROR | Unexpected execution failure. The report is unavailable. | 1 |

A successful `demo` or `check` exits zero if the observation matched its fixture, including an expected refusal. LIMIT is a test label for a known wrong answer, never a production status.

## Further reading

- [Completeness Information and Its Application to Query Processing](https://www.vldb.org/conf/1986/P170.PDF) by Amihai Motro, VLDB 1986.
- [Completeness of Queries over Incomplete Databases](https://www.vldb.org/pvldb/vol4/p749-razniewski.pdf) by Simon Razniewski and Werner Nutt, 2011.
- DuckDB documents [CTE evaluation](https://duckdb.org/docs/2.0/sql/query_syntax/with), [macros](https://duckdb.org/docs/2.0/sql/statements/create_macro), [assertions in transactions](https://duckdb.org/2024/09/25/changing-data-with-confidence-and-acid) and [Polars integration](https://duckdb.org/docs/2.0/guides/python/polars).
- [Semantic Evaluation for Text-to-SQL with Distilled Test Suites](https://aclanthology.org/2020.emnlp-main.29/) discusses testing generated queries against multiple database instances.
