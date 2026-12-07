# Do grouped sources improve standalone answers?

Both models answered all 35 questions against the same U2 library. The service returned source ranges grouped at ingestion under a budget of 760 or 900 tokens. The unchanged passage controls ran on the same files and questions.

## All 35 questions

| Reader | Luna correct / supported | Sol correct / supported | Mean rendered tokens | Mean original packet tokens | Median Luna / Sol answer seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source bundle, 760-token ceiling | 26 / 22 | 32 / 29 | 744.4 | 744.4 | 10.09 / 10.66 |
| Source bundle, 900-token ceiling | 28 / 25 | 31 / 31 | 881.9 | 881.9 | 10.68 / 10.19 |
| Ordinary passages | 29 / 26 | 32 / 31 | 888.4 | 888.4 | 80.36 / 75.24 |
| Passages plus nearby text | 27 / 23 | 31 / 28 | 887.8 | 887.8 | 78.43 / 81.57 |
| 425-token passages and a full neighbor | 27 / 23 | 33 / 29 | 890.9 | 890.9 | 84.9 / 90.16 |
| Short and long passages | 27 / 22 | 32 / 31 | 887.9 | 887.9 | 13.47 / 15.38 |

## Paired differences in fully supported answers

| Questions | Reader | Comparison | Wins / losses | Change in points | Paired 95% interval |
| --- | --- | --- | ---: | ---: | ---: |
| all | Source bundle, 760-token ceiling | Ordinary passages | 3 / 9 | -8.57 | -18.57 to 0.0 |
| all | Source bundle, 760-token ceiling | Passages plus nearby text | 3 / 3 | 0.0 | -7.14 to 7.14 |
| all | Source bundle, 760-token ceiling | 425-token passages and a full neighbor | 7 / 8 | -1.43 | -12.86 to 10.0 |
| all | Source bundle, 760-token ceiling | Short and long passages | 2 / 4 | -2.86 | -7.14 to 1.43 |
| all | Source bundle, 900-token ceiling | Ordinary passages | 3 / 4 | -1.43 | -7.14 to 4.29 |
| all | Source bundle, 900-token ceiling | Passages plus nearby text | 7 / 2 | 7.14 | 0.0 to 14.32 |
| all | Source bundle, 900-token ceiling | 425-token passages and a full neighbor | 7 / 3 | 5.71 | -5.71 to 17.14 |
| all | Source bundle, 900-token ceiling | Short and long passages | 3 / 0 | 4.29 | 0.0 to 8.57 |

Trials used one answer call. Measured native times include provider scheduling and the shared host. The catalogue cost 160 Sol calls and 2,705,326 gross provider tokens to create. The comparison file records break-even query counts at three cache and output price assumptions.

[Paired results, token costs and receipt hashes](u2-bundle/standalone-comparison.json) · Blind review decisions
