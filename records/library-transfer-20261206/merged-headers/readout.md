# Which worksheet cells can safely inherit a merged header?

A spreadsheet explicitly records that a header spans several columns. That proves where the text was drawn. A full-width report title can span those same columns. On 108 fresh native workbooks from 12 statistical publishers, the distinction changed which links a retrieval service should offer.

**The frozen reader recovered 1,427 plausible parent-to-value links across 71 merge groups in 17 workbooks.** Both independent panels contributed, with 1,040 links in the first and 387 in the second. The existing reader could attach a same-column field but could never supply this exact parent from another column. Blindly copying every physical merge would have linked a numeric or other data cell to a title, note or data item 1,636 times.

| Decision on source pairs ending in a human-labeled DATA cell | Plausible header and value in the same marked table | Wrong parent role or table | Abstained |
|---|---:|---:|---:|
| Current same-column field, any alternative heading | 123 | 5 | 5,737 |
| Every physical merge | 4,229 | 1,636 | 0 |
| Frozen selective merge rule | 1,427 | 0 | 4,438 |

The current row measures a *different* available field. It shows how often a useful same-column alternative already existed in this selected geometry. Only four of the 1,427 recovered cases had such an alternative in the current reader. A search through enough neighboring text could still recover a parent independently. These are links the service can supply automatically, not additional correct model answers. [Paired source results](results.json)

**51 additional activations ended in cells that human annotators classified as HEADER.** Counting those as failures when delivering a final data value gives 1,427 plausible links out of 1,478 issued, or 96.5%. The rule recovered 33.7% of the 4,229 plausible displaced-parent pairs. There were 5,865 data-ending pairs but only 4,266 distinct destination cells because some destinations fell below multiple merges. The 71 successful merge groups occurred in seven publishers, and the Japanese statistical office accounted for 720 of the 1,427. The 1,427 repetitions are not independent trials.

## What the reader actually does

It reads the declared native merge rectangle and looks for independently populated heading groups beside it. It requires at least two distinct child labels inside the span immediately below, an intervening body with no empty break, and another numeric value adjacent in the target column. For an accepted cell it returns the original parent, child and value, all three worksheet addresses, the merge range and the workbook revision. An ordinary search can still open the underlying row when the rule abstains.

For example, one original has a merged customs-trade heading “Share (%)” over four importer columns. The intermediate header identifies light importers. Together they give the number underneath an interpretation that a number or an importer name alone cannot supply. Another sheet has a valid high-level industrial classification and a further qualifier on a deeper header row. Returning a true parent need not return the entire qualification. Independent original-source reviews

## What the study covered

StatSheets v1.1.0 contains 737 human-annotated sheets from 14 statistical organizations. We selected at most 12 distinct, native XLSX workbooks per publisher under a 3 MiB limit, using source identity alone and selecting one sheet per unique original. Of 239 eligible release entries, 108 were selected across 12 publishers. Each source blob matched the independent release's Git digest. No question, answer or evaluation label entered the rule or the selection. The two panels contain 56 and 52 workbooks. The original native selection covers 23.4 MB of files. [StatSheets archive and terms](https://doi.org/10.5281/zenodo.21975228) · Frozen rule and source identities

Exact alignment between the native grid and the annotators' compressed table addresses succeeded on 107 sheets. The one rejected sheet had no candidate pairs. Across those aligned sheets, 63 contained native merges and 48 had a labeled data value beneath one in the studied window. The denominator includes empty opportunities, parseable plain grids and the unaligned file. The opportunity definition includes the first eight rows below the original merged heading and interior columns only. Deeper data, vertically merged row headers, hand-drawn formats and other workbook families require separate testing.

Two source-only reviewers independently reopened 12 distinct original workbooks from seven publishers and verified all 12 sampled parent–child–value relationships. Each workbook appeared on one reviewer’s form. One reviewer found a deeper qualifier missing in a Japanese industry table; the other cautioned that the printed ILO code “zj” should be preserved literally. A separate fresh reopening validated all 1,478 issued receipts and rejected changed revisions and altered original labels. First review · Second review · Full receipt replay

The human reference labels assign cell roles and table boundaries, rather than individual parent-child relationships. The independent native-source audit therefore inspects the actual claim separately. The local prediction-and-file-writing runs took 76.0 seconds for panel A and 50.6 seconds for panel B on this machine, executed concurrently. They include opening each native workbook with and without formula caches, computing original coordinate maps and saving all opportunities and cases. They are ingestion timings. Rendering the two original headers with the value added a median of 17 source tokens and a mean of 18.5, using cl100k_base and a newline between the three values. This excludes citation handles and model instructions. There were no answer-model calls or Azure costs. [Source-only protocol](../../../demo/library_transfer/merged_headers/protocol.md)

## A literal type check produced three false alarms

The separate type screen found 612 cells literally labeled “Year,” “Month” or “Quarter.” It had insufficient or ambiguous neighboring values in 573 cases, found 36 consistent with its expected datatype, and flagged three as contradictions. In each of the three flagged originals “Month” means **elapsed age in months**. Values starting at 24 or 61 are entirely valid. The proposed calendar-month interpretation was wrong all three times. A workbook can supply a verifiable string and geometry while the model still needs surrounding text to interpret its semantics. Do not promote this name-only refusal as an authority on what a field means. Every typed-field decision

For the library, the defensible capability is an optional source-qualified parent and child that both reopen with the value. The experiment establishes a useful but incomplete structural relation under a selected geometry, with a real refusal case and independently annotated controls. It does not establish faster or more accurate answers over general file libraries. A blind, matched-budget answer test, with nearby-text controls on unrelated workbook publishers, is still needed for that claim.
