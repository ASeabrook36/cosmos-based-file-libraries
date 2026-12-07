# Description-ranked search on U1

All 29 standalone, whole-library questions were answered independently by each model. Each arm used one search and one answer turn. Two blind reviewers graded the original citations, with a third review for disagreements. The description was used only for indexing.

| Evidence returned | Luna correct / fully supported | Sol correct / fully supported | Mean source tokens | Median answer seconds, Luna / Sol |
| --- | ---: | ---: | ---: | ---: |
| Description-ranked original excerpts | 19 / 17 | 24 / 24 | 675.1 | 62.94 / 49.59 |
| Short and long passages at the same per-question cap | 19 / 17 | 21 / 21 | 658.9 | 54.86 / 44.76 |
| Ordinary passages at 900 | 22 / 18 | 24 / 22 | 887.3 | 60.07 / 62.37 |
| Ordinary passages with nearby text at 900 | 18 / 16 | 22 / 22 | 887 | 51.45 / 66.81 |
| Deterministic structure at 900 | 19 / 16 | 21 / 21 | 888.6 | 51.74 / 61.68 |
| 425-token passages with a full neighbor at 900 | 23 / 17 | 22 / 22 | 888.3 | 51.15 / 55.76 |
| Short and long passages at 900 | 20 / 17 | 22 / 22 | 888.3 | 106.04 / 103.54 |

The following comparisons count a win when only the description-ranked reader gave a fully supported answer. Intervals resample whole questions within source family and preserve the pairing between models.

| Comparison | Wins / losses | Difference in percentage points | Paired 95% interval in points |
| --- | ---: | ---: | ---: |
| Short and long passages at the same per-question cap | 5 / 2 | 5.17 | -3.45 to 13.79 |
| Ordinary passages at 900 | 8 / 7 | 1.72 | -10.34 to 13.79 |
| Ordinary passages with nearby text at 900 | 7 / 4 | 5.17 | -5.17 to 15.52 |
| Deterministic structure at 900 | 5 / 1 | 6.9 | -1.72 to 17.24 |
| 425-token passages with a full neighbor at 900 | 7 / 5 | 3.45 | -10.34 to 15.52 |
| Short and long passages at 900 | 4 / 2 | 3.45 | -3.45 to 12.07 |

## Cost to install and serve

Creating this catalogue took 153 Sol calls, 2,331,349 input tokens including 1,634,816 cached, and 234,633 output tokens. It took 47.9 minutes on four native workers. The estimates below use the actual full provider usage on each paired answer. Positive savings repay catalogue installation after the stated number of queries to an unchanged library. The estimates assume a common per-unit rate for the ingestion and answering model. For a compiler three times as expensive per weighted token, multiply the break-even query count by three.

| Model and comparison | Gross tokens saved per answer | Gross break-even queries | Weighted tokens saved per answer | Weighted break-even queries |
| --- | ---: | ---: | ---: | ---: |
| Luna · Short and long passages at the same per-question cap | -21.1 | No payback | 558.3 | 3,642 |
| Sol · Short and long passages at the same per-question cap | -9.4 | No payback | 628.7 | 3,234 |
| Luna · Ordinary passages at 900 | 215.6 | 11,901 | 240.8 | 8,446 |
| Sol · Ordinary passages at 900 | 226.6 | 11,323 | 9.7 | 208,790 |
| Luna · Ordinary passages with nearby text at 900 | 200.1 | 12,822 | -355.5 | No payback |
| Sol · Ordinary passages with nearby text at 900 | 229.5 | 11,180 | -208.6 | No payback |
| Luna · Deterministic structure at 900 | 214.1 | 11,983 | -129.8 | No payback |
| Sol · Deterministic structure at 900 | 229.2 | 11,197 | 5.0 | 408,326 |
| Luna · 425-token passages with a full neighbor at 900 | 209.7 | 12,238 | 129.7 | 15,671 |
| Sol · 425-token passages with a full neighbor at 900 | 252.7 | 10,155 | -179.6 | No payback |
| Luna · Short and long passages at 900 | 212.1 | 12,096 | 645.2 | 3,152 |
| Sol · Short and long passages at 900 | 218.2 | 11,760 | 647.8 | 3,139 |

Gross accounting weights every input and output token equally. Weighted accounting assigns one unit to an uncached input token, 0.1 to a cached input token, and five to an output token. These are sensitivity assumptions. Prompt cache reuse and shared-host timings can vary between runs. Retrieval-only timings, footprint and source-only counts are in the separate transfer report.

[Verified native outcome file](menu-core-u1/supported-7-arms.json) · Usage by model and cache assumption · Equal cached-prefix sensitivity · [Original-source transfer and local search costs](ingestion-description-transfer.md)
