# Opening the first affordable physical page in financial filings

The hybrid ranking was identical across all three methods. All 150 original FinanceBench questions searched 368 complete filing records, containing 53,803 physical pages across 363 distinct PDF revisions. Each response budget includes its citations. Source recall counts four-word phrases from the publisher’s marked supporting excerpts on their specified pages.

| Passage size | Token cap | Whole pages opened | Passage phrase recall | Neighbor phrase recall | Whole-page phrase recall | Gain vs stronger control, 95% interval | All cited pages, passage / near / whole | Whole excerpt, passage / near / whole |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 190 | 900 | 85/150 | 7.1% | 7.7% | 6.8% | -0.9 pp [-3.2, +0.4] | 22 / 17 / 15 | 3 / 3 / 3 |
| 190 | 1900 | 150/150 | 8.6% | 10.8% | 11.6% | +0.8 pp [-0.0, +1.9] | 26 / 22 / 22 | 3 / 5 / 7 |
| 190 | 5000 | 150/150 | 14.0% | 14.3% | 13.7% | -0.6 pp [-3.8, +1.1] | 41 / 30 / 28 | 6 / 7 / 8 |
| 425 | 900 | 79/150 | 8.3% | 7.8% | 7.9% | -0.4 pp [-2.2, +0.1] | 15 / 15 / 15 | 6 / 4 / 5 |
| 425 | 1900 | 150/150 | 9.6% | 8.9% | 9.1% | -0.5 pp [-2.5, +0.3] | 18 / 16 / 16 | 7 / 6 / 9 |
| 425 | 5000 | 150/150 | 15.1% | 14.3% | 14.4% | -0.7 pp [-3.7, +0.2] | 28 / 23 / 24 | 10 / 10 / 13 |

The paired intervals resample original filing revisions 6,000 times, reselecting the stronger ordinary reader each time. The 190-token ranking is primary. A 425-token ranking checks sensitivity.

190-token passages had 0 mismatches across 300 previously saved control openings.
425-token passages had 0 mismatches across 300 previously saved control openings.

| Passage size | Cap | Mean tokens, passage / near / whole | Median local rendering milliseconds, passage / near / whole |
|---:|---:|---:|---:|
| 190 | 900 | 893 / 900 / 899 | 55.3 / 10.4 / 5.0 |
| 190 | 1900 | 1898 / 1898 / 1898 | 34.8 / 25.4 / 24.2 |
| 190 | 5000 | 4998 / 4998 / 4999 | 119.5 / 104.6 / 100.0 |
| 425 | 900 | 899 / 898 / 898 | 24.5 / 11.6 / 5.5 |
| 425 | 1900 | 1900 / 1898 / 1899 | 30.8 / 20.8 / 20.3 |
| 425 | 5000 | 4999 / 4999 / 4999 | 100.8 / 75.3 / 74.7 |

All methods reuse the same precomputed ranks and original projections. Local rendering times omit retrieval, agent reading, and answer generation. Opening order was fixed and page-text caches were shared, so small timing differences can reflect cache warmth. The source-only metric credits only the publisher’s marked filing and page. A prior independent audit found sufficient equivalent evidence in a different reporting year for at least five of twelve sampled questions.

[190-token results](190/results.json) · [425-token results](425/results.json) · Conditional first-page diagnostics · Independent source audit
