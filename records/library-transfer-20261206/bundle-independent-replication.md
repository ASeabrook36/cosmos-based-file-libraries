# Selecting groups of original passages before people search

At ingestion, a language model wrote short search descriptions and identified one or more related line ranges in each file. During search the service ranked those descriptions along with lexical and dense passage matches, then delivered the original lines with their citations. The answer model got a single evidence packet. This test compared the 760- and 900-token packets with four unchanged passage strategies capped at 900.

The first and second libraries contained 72 and 71 indexed files. The 64 standalone questions drew on 46 distinct original files. Each search ran across its entire library. Each model answered every question, and blinded review required factual correctness and visible source support for the answer.

| Reader | First library Luna / Sol · 29 each | Independent library Luna / Sol · 35 each | Mean source tokens | Median lookup ms | Median end-to-end seconds Luna / Sol |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source bundle, 760-token ceiling | 21 / 22 | 22 / 29 | 745.8 | 27.7 | 18.14 / 20.35 |
| Source bundle, 900-token ceiling | 19 / 22 | 25 / 31 | 883.6 | 29.8 | 19.18 / 17.87 |
| Ordinary passages | 18 / 22 | 26 / 31 | 887.9 | 13.5 | 66.01 / 66.58 |
| Passages plus nearby text | 16 / 22 | 23 / 28 | 887.4 | 17.4 | 67.81 / 68.68 |
| 425-token passages and a full neighbor | 17 / 22 | 23 / 29 | 889.7 | 17.7 | 68.8 / 70.27 |
| Short and long passages | 17 / 22 | 22 / 31 | 888.1 | 24.2 | 29.45 / 32.26 |

## Paired outcomes over both libraries

| Candidate | Ordinary control | Wins / losses | Change in points | 95% interval across original files |
| --- | --- | ---: | ---: | ---: |
| Source bundle, 760-token ceiling | Ordinary passages | 9 / 12 | -2.34 | -9.52 to +5.00 |
| Source bundle, 760-token ceiling | Passages plus nearby text | 11 / 6 | +3.91 | -2.17 to +10.29 |
| Source bundle, 760-token ceiling | 425-token passages and a full neighbor | 16 / 13 | +2.34 | -6.35 to +10.94 |
| Source bundle, 760-token ceiling | Short and long passages | 10 / 8 | +1.56 | -4.69 to +7.81 |
| Source bundle, 900-token ceiling | Ordinary passages | 9 / 9 | +0.00 | -6.25 to +6.67 |
| Source bundle, 900-token ceiling | Passages plus nearby text | 14 / 6 | +6.25 | +0.00 to +13.08 |
| Source bundle, 900-token ceiling | 425-token passages and a full neighbor | 14 / 8 | +4.69 | -3.79 to +13.11 |
| Source bundle, 900-token ceiling | Short and long passages | 10 / 5 | +3.91 | -3.03 to +10.61 |

## What it costs

Building both catalogues took 313 included Sol calls and 5,271,308 gross provider tokens. Both answer models used the same catalogue. The break-even calculation charges the full installation and uses the actual observed query mix. A blank payback means the candidate had no positive per-query savings at those token weights.

| 760-token bundle compared with | Luna / Sol payback at equal token weights | Luna / Sol payback at 0.1× cached input and 5× output |
| --- | ---: | ---: |
| Ordinary passages | 38,342 / 35,279 | — / 4,645 |
| Passages plus nearby text | 41,676 / 35,944 | — / 8,795 |
| 425-token passages and a full neighbor | 39,949 / 31,264 | — / 6,882 |
| Short and long passages | 38,233 / 35,640 | — / 6,285 |

Actual runtime includes native CLI startup and model scheduling under shared host load. Catalogue cost and the range of timing across runs matter separately from the reduction in visible source tokens. These are included-quota measurements, with no Azure expenditure.

Question-paired results and provider usage · First-library gate · Independent replication
