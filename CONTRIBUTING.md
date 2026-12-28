# Add one failure mode

Start with the exact business question. Describe the plausible wrong conclusion and the independent evidence needed to rule it out. Prefer a small counterexample whose expected outcome can be checked by hand. Keep fixtures synthetic.

1. Choose a report in [sql](sql) and add a uniquely named section to the corresponding [case file](cases). Give it a problem and a proposed check. The runner executes trusted SQL from the repository. Review changes before running them.
2. Use `inject` for a data change. Keep an independent expected list of `rows` or `refuse` diagnostics. Include `plain` to lock down an especially misleading ordinary result. Sort row expectations in output column order. Unknown keys use `<null>` in the fixture.
3. Put report-specific checks into its checked statement. Keep shared rules in [contracts.sql](sql/contracts.sql). Each issue has a code and a business ID. Return all violations to the publication macro even if you exclude bad keys from the calculation.
4. Include a clean or boundary case that would expose over-rejection. A deliberately undetected error must show both the actual `rows` and an independent `truth`. This gets the LIMIT label. The schema allows no silent skip or N/A classification.
5. Regenerate the inventory, run the suite and inspect the specific case.

```sh
python lab.py inventory --write
python lab.py check
python -m unittest discover -s tests -v
python lab.py demo D03
```

For example, the following fixture tests an unknown event time. Change the ID before adding a new example.

```toml
[D09]
problem = "Unknown handover time silently excluded by WHERE"
check = "Require a known timestamp in the reporting window."
inject = "UPDATE carrier.receipts SET accepted_at=NULL WHERE id='P102'"
refuse = ["BAD_RECEIPT_TIME/P102"]
```

Mistakes in the SQL itself can be simulated with a single exact `replace` pair as in D31. A database file alone cannot store that mutation. Use the demo command for it. Keep additions concise, skip generated databases and avoid including any credentials or production records.
