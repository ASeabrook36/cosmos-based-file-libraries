# Verified reading menus on previously unused policy, government and contract files

Each of the two models answered 32 original user questions (16 privacy policies and 16 public-service pages) and eight additional expert-authored contract hypotheses. Each question had a different active file. All four paths knew its identity. Human questions form the primary estimate. Each paired interval resamples original files within family and keeps both models together.

The interactive readers received identical ranked excerpts and the same two-attempt read tool. Verified menus showed applicable operations and source-token prices per hit. Flat and nearby readers instead spent their allowance in a single response. All paths had the same 1,200-token ceiling. Each of the 16 government files had usable authored structure. The other 24 released files contained transcripts without retained section markup. Only one of 40 cases would change the menu solely by switching from a file-wide to a per-hit list at equal prices, below the eight-file threshold to test that isolated change.

## Human questions

| Interface | Model | Fully supported / 32 | Correct / 32 | Mean source tokens | Mean input / cached / output tokens | Median end-to-end s |
| --- | --- | --- | --- | --- | --- | --- |
| static | Luna | 19 | 22 | 393.3 | 35605.7 / 30100 / 200.0 | 107.78 |
| static | Sol | 22 | 25 | 484.8 | 52904.8 / 46828 / 255 | 17.71 |
| verified | Luna | 16 | 22 | 422.7 | 35752.5 / 30336 / 180.8 | 61.65 |
| verified | Sol | 23 | 25 | 581.1 | 52655.1 / 45764 / 275.3 | 17.89 |
| flat | Luna | 11 | 22 | 1035.4 | 12414.4 / 8684 / 212.4 | 60.99 |
| flat | Sol | 25 | 26 | 1035.4 | 14464.4 / 10688 / 306.4 | 14.33 |
| nearby | Luna | 17 | 21 | 1035.8 | 12414.6 / 8768 / 204.2 | 116.35 |
| nearby | Sol | 26 | 26 | 1035.8 | 14464.6 / 9304 / 307.8 | 14.62 |

## Fully supported answers by family

| Cases (both tiers) | General menu | Verified menu | Flat | Nearby |
| --- | --- | --- | --- | --- |
| all (80) | 45 | 44 | 44 | 52 |
| human (64) | 41 | 39 | 36 | 43 |
| government (32) | 23 | 23 | 20 | 26 |
| privacy (32) | 18 | 16 | 16 | 17 |
| positive privacy key (24) | 10 | 8 | 9 | 9 |
| empty privacy key (8) | 8 | 8 | 7 | 8 |
| contract (16) | 4 | 5 | 8 | 9 |
| negative contract key (6) | 2 | 2 | 3 | 3 |
| audited valid only (14) | 9 | 8 | 11 | 12 |
| all except audited questionable (64) | 35 | 33 | 33 | 41 |

## Verified menu against controls

| Population | Control | Wins / losses / ties | Change, pp | 95% source-cluster interval, pp |
| --- | --- | --- | --- | --- |
| human | static | 4 / 6 / 54 | -3.12 | [-12.5, 6.25] |
| human | flat | 11 / 8 / 45 | 4.69 | [-9.38, 18.75] |
| human | nearby | 5 / 9 / 50 | -6.25 | [-17.19, 3.12] |
| all | static | 5 / 6 / 69 | -1.25 | [-8.75, 6.25] |
| all | flat | 11 / 11 / 58 | 0.0 | [-12.5, 11.25] |
| all | nearby | 5 / 13 / 62 | -10.0 | [-20.0, -1.25] |
| government | static | 3 / 3 / 26 | 0.0 | [-15.62, 15.62] |
| government | flat | 7 / 4 / 21 | 9.38 | [-9.38, 28.12] |
| government | nearby | 2 / 5 / 25 | -9.38 | [-21.88, 3.12] |
| privacy | static | 1 / 3 / 28 | -6.25 | [-18.75, 6.25] |
| privacy | flat | 4 / 4 / 24 | 0.0 | [-18.75, 18.75] |
| privacy | nearby | 3 / 4 / 25 | -3.12 | [-21.88, 12.5] |
| contract | static | 1 / 0 / 15 | 6.25 | [0.0, 18.75] |
| contract | flat | 0 / 3 / 13 | -18.75 | [-43.75, 0.0] |
| contract | nearby | 0 / 4 / 12 | -25.0 | [-50.0, -6.25] |

## Tool behavior on all 40 files

| Menu | Model | Opens by type | Unsuccessful attempts | No successful read / 40 | Mean menu tokens |
| --- | --- | --- | --- | --- | --- |
| static | Luna | nearby 24, section 12 | 7 | 5 | 56 |
| static | Sol | nearby 51, section 9 | 10 | 0 | 56 |
| verified | Luna | nearby 26, section 14 | 3 | 2 | 83.2 |
| verified | Sol | nearby 53, section 12 | 1 | 0 | 83.2 |

## Provider latency and recovery

| Reader | Model | Provider attempts for 40 answers | Cases with retries | Median final successful attempt and lookup, seconds | Median retry-inclusive seconds |
| --- | --- | --- | --- | --- | --- |
| static | Luna | 46 | 4 | 88.21 | 116.65 |
| static | Sol | 40 | 0 | 17.5 | 17.5 |
| verified | Luna | 43 | 3 | 63.96 | 71.65 |
| verified | Sol | 40 | 0 | 17.14 | 17.14 |
| flat | Luna | 44 | 4 | 62.56 | 107.59 |
| flat | Sol | 40 | 0 | 13.27 | 13.27 |
| nearby | Luna | 53 | 11 | 67.53 | 116.35 |
| nearby | Sol | 40 | 0 | 13.63 | 13.63 |

## Trial accounting

| Stage | Phase | Distinct sessions | Provider attempts | Input | Cached input | Output | Sum of session seconds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| menu-public-verified | review | 86 | 86 | 1525577 | 1081088 | 48641 | 1258.44 |
| menu-public-verified | answer | 160 | 169 | 7114405 | 6175616 | 35559 | 12488.96 |
| menu-public-passages | review | 85 | 85 | 1731450 | 1028352 | 53387 | 1344.73 |
| menu-public-passages | answer | 160 | 174 | 2152286 | 1496320 | 35808 | 11263.19 |
| menu-public-passages | archived incomplete transport | 1 | 3 | None | None | None | 630.15 |

Cached tokens are included in input. Session wall time includes hosted model and local tool work; ordinary search latency per arm uses the common lookup plus the combined packing cost for both controls, a conservative upper bound. The account guard recorded every provider attempt. These totals describe included Codex sessions and provide no Azure price estimates.

The graded answers used historical benchmark references and the exact originals each model saw. The judges allowed genuine source-backed alternatives. Four policy questions had zero marked relevant sentences and remained in all results. The three negative contract keys use a published absence classification. The separate 15-file blind source audit records reference weaknesses. All files were active at query time. Whole-library discovery, modern policy advice and other source formats need separate evidence.
