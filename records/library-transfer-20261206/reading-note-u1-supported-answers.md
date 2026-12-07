# Does the agent benefit from seeing an ingestion note?

Both models answered all 29 questions against the same U1 library. A source-bound note was available on 26. The two arms show identical original passages. One also shows a generated reading note. Blind judges checked the original text and citations.

## All 29 questions

| Reader | Luna correct / supported | Sol correct / supported | Mean rendered tokens | Mean original packet tokens | Median Luna / Sol answer seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matched originals alone | 22 / 21 | 25 / 22 | 812.4 | 812.4 | 70.58 / 106.35 |
| Identical originals and generated reading note | 20 / 16 | 24 / 22 | 886.1 | 812.4 | 86.62 / 87.23 |
| Ordinary passages | 22 / 18 | 24 / 22 | 887.3 | 887.3 | 60.07 / 62.37 |
| Passages plus nearby text | 18 / 16 | 22 / 22 | 887 | 887 | 51.45 / 66.81 |
| 425-token passages and a full neighbor | 23 / 17 | 22 / 22 | 888.3 | 888.3 | 51.15 / 55.76 |
| Short and long passages | 20 / 17 | 22 / 22 | 888.3 | 888.3 | 106.04 / 103.54 |

## Questions with a qualifying reading note

| Reader | Luna correct / supported | Sol correct / supported | Mean rendered tokens | Mean original packet tokens | Median Luna / Sol answer seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matched originals alone | 20 / 19 | 23 / 20 | 804.0 | 804.0 | 71.86 / 110.05 |
| Identical originals and generated reading note | 18 / 14 | 22 / 20 | 886.2 | 804.0 | 93.89 / 88.46 |
| Ordinary passages | 20 / 16 | 22 / 20 | 887.5 | 887.5 | 56.89 / 63.14 |
| Passages plus nearby text | 16 / 15 | 20 / 20 | 887.4 | 887.4 | 51.6 / 61.55 |
| 425-token passages and a full neighbor | 20 / 16 | 20 / 20 | 888.0 | 888.0 | 52.82 / 55.3 |
| Short and long passages | 18 / 15 | 20 / 20 | 887.7 | 887.7 | 105.19 / 100.87 |

## Paired differences in fully supported answers

| Questions | Reader | Comparison | Wins / losses | Change in points | Paired 95% interval |
| --- | --- | --- | ---: | ---: | ---: |
| all | Identical originals and generated reading note | Matched originals alone | 2 / 7 | -8.62 | -18.97 to 0.0 |
| all | Identical originals and generated reading note | Ordinary passages | 5 / 7 | -3.45 | -13.79 to 6.9 |
| all | Identical originals and generated reading note | Passages plus nearby text | 4 / 4 | 0.0 | -6.9 to 6.9 |
| all | Identical originals and generated reading note | 425-token passages and a full neighbor | 6 / 7 | -1.72 | -15.52 to 12.07 |
| all | Identical originals and generated reading note | Short and long passages | 4 / 5 | -1.72 | -13.79 to 10.34 |
| all | Matched originals alone | Ordinary passages | 6 / 3 | 5.17 | -3.45 to 13.79 |
| activated | Identical originals and generated reading note | Matched originals alone | 2 / 7 | -9.62 | -19.23 to 0.0 |
| activated | Identical originals and generated reading note | Ordinary passages | 5 / 7 | -3.85 | -15.38 to 7.69 |
| activated | Identical originals and generated reading note | Passages plus nearby text | 3 / 4 | -1.92 | -9.62 to 5.77 |
| activated | Identical originals and generated reading note | 425-token passages and a full neighbor | 5 / 7 | -3.85 | -19.23 to 9.62 |
| activated | Identical originals and generated reading note | Short and long passages | 4 / 5 | -1.92 | -15.38 to 11.54 |
| activated | Matched originals alone | Ordinary passages | 6 / 3 | 5.77 | -3.85 to 13.46 |

Trials used one answer call. Measured native times include provider scheduling and the shared host. The catalogue cost 153 Sol calls and 2,565,982 gross provider tokens to create. The comparison file records break-even query counts at three cache and output price assumptions.

[Paired results, token costs and receipt hashes](reading-note-u1/standalone-comparison.json) · Blind review decisions
