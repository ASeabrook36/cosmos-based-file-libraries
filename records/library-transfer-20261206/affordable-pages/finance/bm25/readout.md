# Opening the first affordable physical page in financial filings

The bm25 ranking was identical across all three methods. All 150 original FinanceBench questions searched 368 complete filing records, containing 53,803 physical pages across 363 distinct PDF revisions. Each response budget includes its citations. Source recall counts four-word phrases from the publisher’s marked supporting excerpts on their specified pages.

| Passage size | Token cap | Whole pages opened | Passage phrase recall | Neighbor phrase recall | Whole-page phrase recall | Gain vs stronger control, 95% interval | All cited pages, passage / near / whole | Whole excerpt, passage / near / whole |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 190 | 900 | 82/150 | 5.5% | 6.6% | 6.4% | -0.2 pp [-1.7, +0.3] | 18 / 14 / 12 | 2 / 2 / 2 |
| 190 | 1900 | 150/150 | 7.7% | 10.2% | 10.4% | +0.2 pp [-1.7, +1.7] | 22 / 20 / 20 | 4 / 5 / 7 |
| 190 | 5000 | 150/150 | 10.3% | 12.0% | 12.7% | +0.7 pp [-0.8, +1.9] | 33 / 26 / 23 | 4 / 6 / 9 |
| 425 | 900 | 77/150 | 7.3% | 7.0% | 7.0% | -0.3 pp [-2.1, +0.0] | 14 / 13 / 13 | 5 / 4 / 4 |
| 425 | 1900 | 150/150 | 9.6% | 8.7% | 9.0% | -0.6 pp [-2.5, +0.4] | 17 / 16 / 16 | 7 / 6 / 9 |
| 425 | 5000 | 150/150 | 13.3% | 13.3% | 12.9% | -0.3 pp [-2.4, +0.3] | 23 / 21 / 21 | 10 / 10 / 13 |

The paired intervals resample original filing revisions 6,000 times, reselecting the stronger ordinary reader each time. The 190-token ranking is primary. A 425-token ranking checks sensitivity.

190-token passages had 0 mismatches across 300 previously saved control openings.
425-token passages had 0 mismatches across 300 previously saved control openings.

| Passage size | Cap | Mean tokens, passage / near / whole | Median local rendering milliseconds, passage / near / whole |
|---:|---:|---:|---:|
| 190 | 900 | 893 / 899 / 899 | 42.3 / 7.0 / 4.6 |
| 190 | 1900 | 1898 / 1897 / 1899 | 25.3 / 16.9 / 16.3 |
| 190 | 5000 | 4998 / 4998 / 4998 | 82.9 / 70.4 / 68.4 |
| 425 | 900 | 900 / 898 / 898 | 14.4 / 6.7 / 2.0 |
| 425 | 1900 | 1900 / 1899 / 1899 | 21.0 / 13.4 / 13.6 |
| 425 | 5000 | 4998 / 4999 / 4999 | 72.4 / 49.0 / 45.8 |

All methods reuse the same precomputed ranks and original projections. Local rendering times omit retrieval, agent reading, and answer generation. Opening order was fixed and page-text caches were shared, so small timing differences can reflect cache warmth. The source-only metric credits only the publisher’s marked filing and page. A prior independent audit found sufficient equivalent evidence in a different reporting year for at least five of twelve sampled questions.

[190-token results](190/results.json) · [425-token results](425/results.json) · Conditional first-page diagnostics · Independent source audit
