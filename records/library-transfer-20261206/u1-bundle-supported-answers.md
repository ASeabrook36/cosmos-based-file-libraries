# Do grouped sources improve standalone answers?

Both models answered all 29 questions against the same U1 library. The service returned source ranges grouped at ingestion under a budget of 760 or 900 tokens. The unchanged passage controls ran on the same files and questions.

## All 29 questions

| Reader | Luna correct / supported | Sol correct / supported | Mean rendered tokens | Mean original packet tokens | Median Luna / Sol answer seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source bundle, 760-token ceiling | 22 / 21 | 23 / 22 | 747.4 | 747.4 | 92.64 / 82.27 |
| Source bundle, 900-token ceiling | 23 / 19 | 23 / 22 | 885.7 | 885.7 | 70.74 / 89.83 |
| Ordinary passages | 22 / 18 | 24 / 22 | 887.3 | 887.3 | 60.07 / 62.37 |
| Passages plus nearby text | 18 / 16 | 22 / 22 | 887 | 887 | 51.45 / 66.81 |
| 425-token passages and a full neighbor | 23 / 17 | 22 / 22 | 888.3 | 888.3 | 51.15 / 55.76 |
| Short and long passages | 20 / 17 | 22 / 22 | 888.3 | 888.3 | 106.04 / 103.54 |

## Paired differences in fully supported answers

| Questions | Reader | Comparison | Wins / losses | Change in points | Paired 95% interval |
| --- | --- | --- | ---: | ---: | ---: |
| all | Source bundle, 760-token ceiling | Ordinary passages | 6 / 3 | 5.17 | -3.45 to 13.79 |
| all | Source bundle, 760-token ceiling | Passages plus nearby text | 8 / 3 | 8.62 | -1.72 to 20.69 |
| all | Source bundle, 760-token ceiling | 425-token passages and a full neighbor | 9 / 5 | 6.9 | -8.62 to 20.69 |
| all | Source bundle, 760-token ceiling | Short and long passages | 8 / 4 | 6.9 | -5.17 to 18.97 |
| all | Source bundle, 900-token ceiling | Ordinary passages | 6 / 5 | 1.72 | -8.62 to 12.07 |
| all | Source bundle, 900-token ceiling | Passages plus nearby text | 7 / 4 | 5.17 | -6.9 to 17.24 |
| all | Source bundle, 900-token ceiling | 425-token passages and a full neighbor | 7 / 5 | 3.45 | -10.34 to 17.24 |
| all | Source bundle, 900-token ceiling | Short and long passages | 7 / 5 | 3.45 | -10.34 to 17.24 |

Trials used one answer call. Measured native times include provider scheduling and the shared host. The catalogue cost 153 Sol calls and 2,565,982 gross provider tokens to create. The comparison file records break-even query counts at three cache and output price assumptions.

[Paired results, token costs and receipt hashes](u1-bundle/standalone-comparison.json) · Blind review decisions
