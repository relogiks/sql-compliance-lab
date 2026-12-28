# Data quality inventory

69 executable cases · 53 refusals · 8 accepted results · 6 valid empty lists · 2 known limitations

Run any case with `python lab.py demo D03`. Change the ID to explore a different failure. Each section links to its SQL and the exact input mutations. See [shared contracts](sql/contracts.sql) for key multiplicity, batch controls, freshness and the publication condition.

**LIMIT** means the query accepted a wrong result. The test reproduces this failure and supplies the independently expected answer. A limit is never credited as a detection.

## Dispatch · Which parcels missed their handover?

[Ordinary SQL](sql/dispatch/plain.sql) · [Checked SQL](sql/dispatch/checked.sql) · [Fixtures and expected outcomes](cases/dispatch.toml)

| ID | Situation | What to check | Expected |
| --- | --- | --- | --- |
| D01 | One late parcel and one exactly on time | Use a strict cut-off on instants with explicit offsets. | ROWS |
| D02 | A genuinely empty exception list | Verify coverage even when all parcels are on time. | EMPTY |
| D03 | One lost receipt replaced by an equal-value duplicate | Count occurrences by ID. Three rows and €500 still reconcile. | REFUSED |
| D04 | The only late receipt disappears | Compare against the manifest before applying the late filter. | REFUSED |
| D05 | A known late parcel but an incomplete list | A witness can establish at least one late handover. This report promises every one. | REFUSED |
| D06 | A duplicated late receipt | Reject repeated receipts even when their timestamps agree. | REFUSED |
| D07 | An unexpected receipt disappears in an inner join | Test coverage in both directions. | REFUSED |
| D08 | Identical duplicate on both sides | Count each input independently. Even two-way EXCEPT ALL misses this. | REFUSED |
| D09 | Unknown handover time silently excluded by WHERE | Require a known timestamp in the reporting window. | REFUSED |
| D10 | Receipt in the future | Bound the event by the historical decision time. | REFUSED |
| D11 | Missing contractual deadline | Require a cut-off before computing lateness. | REFUSED |
| D12 | Depot join multiplies a parcel | Reconcile every late ID against the enriched output. | REFUSED |
| D13 | Depot join loses a parcel | Start reconciliation from the pre-join late set. | REFUSED |
| D14 | Whitespace passes a non-null name test | Require a non-blank depot label after enrichment. | REFUSED |
| D15 | The missing depot is irrelevant to the late list | Only demand a name where the report actually needs it. | ROWS |
| D16 | Both input tables vanish together | Reconcile the expected population to a separately frozen control. | REFUSED |
| D17 | The dispatch office confirms a zero-parcel batch | Accept positive evidence of an empty population. | EMPTY |
| D18 | Missing close record | Require exactly one independent seal for this batch. | REFUSED |
| D19 | An unclosed feed claims a complete zero | Require affirmative closure, even for an empty batch. | REFUSED |
| D20 | Yesterday's snapshot passes the row tests | Require a watermark no more than 15 minutes behind the fixed close. | REFUSED |
| D21 | Exactly 15 minutes behind | Accept the documented inclusive freshness boundary. | ROWS |
| D22 | A future watermark looks fresh | Reject a feed claiming knowledge past the decision time. | REFUSED |
| D23 | Sources refer to different batches | Verify the batch identifier independently of the timestamps. | REFUSED |
| D24 | A required feed has no control record | Aggregate the feed records even when zero rows match. | REFUSED |
| D25 | Competing completion records | Demand a single authoritative control row. | REFUSED |
| D26 | NULL watermark | Reject unknown freshness explicitly. | REFUSED |
| D27 | Whitespace parcel ID on both sides | Validate key content separately from occurrence counts. | REFUSED |
| D28 | NULL receipt key | Name the lost key and retain the invalid unmatched occurrence. | REFUSED |
| D29 | Matching totals with one negative declared value | Enforce the positive value domain per parcel. | REFUSED |
| D30 | Receipt identities swapped | A trusted event-to-ID binding is missing. Key counts alone cannot recover it. | LIMIT |
| D31 | Deadline rule mutated from > to >= | An independently labelled boundary example catches a wrong rule that validates itself. | LIMIT |

## Billing · What posted gross revenue can we certify?

[Ordinary SQL](sql/billing/plain.sql) · [Checked SQL](sql/billing/checked.sql) · [Fixtures and expected outcomes](cases/billing.toml)

| ID | Situation | What to check | Expected |
| --- | --- | --- | --- |
| B01 | Three posted invoices | Reconcile rounded line amounts before reporting €605.00. | ROWS |
| B02 | Equal and opposite invoice errors | Compare expected tax-inclusive cents per ID. The grand total is unchanged. | REFUSED |
| B03 | A wrong invoice total | Reconcile both the affected invoice and published aggregate. | REFUSED |
| B04 | A NULL amount is ignored by SUM | Require positive, known cents and reconcile the aggregate. | REFUSED |
| B05 | Mixed currencies | Reject a foreign amount without a conversion contract. | REFUSED |
| B06 | Unknown posting status | Use IS DISTINCT FROM so NULL cannot fall through the test. | REFUSED |
| B07 | Invoice posted twice | Match occurrence counts before aggregating revenue. | REFUSED |
| B08 | Missing invoice | Anchor coverage to the independently frozen orders. | REFUSED |
| B09 | Tax rate beyond the defined range | Check basis points before calculating line tax. | REFUSED |
| B10 | A half-cent tax boundary | Round positive line tax half up. Fifty cents at 21% yields 61 gross cents. | ROWS |
| B11 | A duplicate sales order hides a missing order | Check expected keys as well as billed keys. | REFUSED |
| B12 | Historical batch total changed | Verify the independent amount seal even when all invoice arithmetic agrees. | REFUSED |

## Stock · Which items are short?

[Ordinary SQL](sql/stock/plain.sql) · [Checked SQL](sql/stock/checked.sql) · [Fixtures and expected outcomes](cases/stock.toml)

| ID | Situation | What to check | Expected |
| --- | --- | --- | --- |
| S01 | All counts balance | A complete stocktake can legitimately return no shortages. | EMPTY |
| S02 | A real shortfall | A valid exception belongs in the published answer. | ROWS |
| S03 | A NaN hides a shortage | Require isfinite before interpreting the measurement. | REFUSED |
| S04 | Infinite sensor reading | A range check against zero alone cannot exclude infinity. | REFUSED |
| S05 | Missing measurement | Distinguish unknown from zero and sufficient inventory. | REFUSED |
| S06 | Fractional count in indivisible units | Require whole units instead of silently rounding. | REFUSED |
| S07 | Negative physical count | Validate the measurement domain before classifying a shortage. | REFUSED |
| S08 | Unknown movement classified as outbound | Check membership of the allowed direction codes. | REFUSED |
| S09 | Orphan movement | Check references to the opening inventory before grouping. | REFUSED |
| S10 | Missing stocktake row | Match required item IDs against the physical count. | REFUSED |
| S11 | Unrecorded movement | Match movements to a separate register of document IDs. | REFUSED |
| S12 | Repeated movement | Count movement IDs before summing signed quantities. | REFUSED |
| S13 | An event belongs to the next period | Use an inclusive start and exclusive close for movements. | REFUSED |
| S14 | An event at exactly local midnight | Recognise the business day start even on the previous UTC date. | EMPTY |
| S15 | Individually plausible events yield impossible book stock | Check the calculated balance as an output invariant. | REFUSED |
| S16 | Two counts for one item | Require the physical count to have the expected grain. | REFUSED |

## Pricing · Which orders differed from the price known at close?

[Ordinary SQL](sql/pricing/plain.sql) · [Checked SQL](sql/pricing/checked.sql) · [Fixtures and expected outcomes](cases/pricing.toml)

| ID | Situation | What to check | Expected |
| --- | --- | --- | --- |
| P01 | Expired price and future correction both join | Use half-open valid time and the latest version known at close. | EMPTY |
| P02 | A backdated correction becomes known before close | Once visible, the correction must affect the comparison. | ROWS |
| P03 | Missing effective price | Demand a matching price for every order before filtering differences. | REFUSED |
| P04 | Two simultaneously effective prices | Count temporal matches even if the price values happen to agree. | REFUSED |
| P05 | Two versions tie at the latest knowledge time | Keep ties with dense_rank and surface ambiguity explicitly. | REFUSED |
| P06 | Reversed validity interval | Validate interval ordering and detect the uncovered order. | REFUSED |
| P07 | Correction has no recording time | Refuse when the historical visibility of a version cannot be established. | REFUSED |
| P08 | An order predates the business day | Check calendar membership even if a price can be found. | REFUSED |
| P09 | A genuine commercial discrepancy | Publish a discrepancy when the price evidence is unambiguous. | ROWS |
| P10 | A future correction is edited again | The original answer must remain stable under changes to later versions. | EMPTY |

Generated from the case files with `python lab.py inventory --write`.
