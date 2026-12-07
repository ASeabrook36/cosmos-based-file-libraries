# Original PDF table rows and their printed headers · hybrid

All 138 reserved original questions searched 368 complete PDF filings. Candidates and ordinary readers shared physical page references and a 900-token source ceiling. The row detector found a row on at least one marked page for 107/138 questions. For 96/138 an annotated excerpt also contained an original detected row label and a number from that same row. This identifies table-like evidence; it does not establish that every such question requires a table.

| Packet | All official pages | Mean page recall | Mean 3-word recall | Mean number recall | Mean source tokens |
| --- | --- | --- | --- | --- | --- |
| flat190 | 20 | 0.14493 | 0.07536 | 0.07984 | 893.31884 |
| near190 | 15 | 0.1087 | 0.07486 | 0.07048 | 899.66667 |
| flat425 | 13 | 0.0942 | 0.0787 | 0.08688 | 899.56522 |
| near425 | 13 | 0.0942 | 0.07362 | 0.0837 | 898.6087 |
| seedHeaders | 21 | 0.1558 | 0.06611 | 0.07022 | 897.26812 |
| seedNearby | 21 | 0.1558 | 0.06605 | 0.06941 | 897.38406 |
| globalHeaders | 23 | 0.17754 | 0.06326 | 0.06672 | 897.65217 |
| globalNearby | 23 | 0.17754 | 0.06327 | 0.06555 | 897.84058 |

| Source locator | Activated / 138 | Rows opened | First row on marked page | One of first 3 | Equal-cost prefix tokens, median | Added lookup ms, median | Both renderings ms, median |
| --- | --- | --- | --- | --- | --- | --- | --- |
| seed | 104 | 267 | 1 | 5 | 194.0 | 1.23 | 28.01 |
| global | 137 | 406 | 3 | 7 | 237.5 | 227.0 | 45.43 |

| Candidate | Metric | Control | Difference, pp | 95% issuer interval |
| --- | --- | --- | --- | --- |
| seed | allPages | seedNearby | 0.0 | [0.0, 0.0] |
| seed | allPages | flat190 | 0.72 | [-1.71, 3.38] |
| seed | phraseRecall | seedNearby | 0.01 | [-0.11, 0.14] |
| seed | phraseRecall | flat425 | -1.26 | [-5.48, 2.6] |
| seed | numericRecall | seedNearby | 0.08 | [-0.05, 0.3] |
| seed | numericRecall | flat425 | -1.67 | [-5.84, 2.49] |
| global | allPages | globalNearby | 0.0 | [0.0, 0.0] |
| global | allPages | flat190 | 2.17 | [-0.82, 5.04] |
| global | phraseRecall | globalNearby | -0.0 | [-0.08, 0.1] |
| global | phraseRecall | flat425 | -1.54 | [-5.63, 2.33] |
| global | numericRecall | globalNearby | 0.12 | [-0.09, 0.45] |
| global | numericRecall | flat425 | -2.02 | [-6.0, 1.88] |

The operation uses unmodified original ranges. Each structured prefix and its physical-neighborhood control begin from identical row selections with exactly equal rendered source and citation cost. The ordinal full-page endpoints and phrase/number recall remain source diagnostics. The preserved source values may be inappropriate for a particular date or comparison. Source-follow-up gate passed: False.

[All 138 source-level outcomes, including both original panels and the table/prose slices](hybrid-results.json) · [Protocol](../../../demo/library_transfer/financial_pdf_rows/protocol.md)
