# Ordinary whole-table answers compared with the native table operation

All 32 original questions have completed answers and independent source grades in both studies. The ordinary model received the original table in source order under a 5,000-token cap. The earlier native stages used 160 or 900 tokens. All 32 whole tables fit and the median was 515 tokens.

| Model / allowance | Ordinary complete table | Ranked passages | Operation on visible cells | Operation on all cells |
|---|---:|---:|---:|---:|
| Luna, 160 | 17/32 | 3/32 | 4/32 | 7/32 |
| Luna, 900 | 17/32 | 12/32 | 13/32 | 15/32 |
| Sol, 160 | 27/32 | 7/32 | 3/32 | 13/32 |
| Sol, 900 | 27/32 | 22/32 | 24/32 | 27/32 |

The cells above count complete, independently supported answers. The middle two native conditions and the all-row operation use the separate trial’s original frozen arms. The latter two include an actual model planning turn before the source-only final answer. The complete-table reader uses one final turn.


| Method across both tiers | Exact values / 64 | Supported / 64 | Mean source tokens | Mean provider input | Mean output | Median seconds |
|---|---:|---:|---:|---:|---:|---:|
| Complete table, 5,000 cap | 45 | 44 | 714 | 13211 | 92 | 6.45 |
| ordinary, 160 cap | 11 | 10 | 160 | 12659 | 104 | 6.75 |
| visible, 160 cap | 12 | 7 | 160 | 25727 | 189 | 14.27 |
| full, 160 cap | 26 | 20 | 160 | 25727 | 190 | 14.50 |
| ordinary, 900 cap | 38 | 34 | 578 | 13071 | 121 | 7.15 |
| visible, 900 cap | 39 | 37 | 594 | 26155 | 213 | 15.59 |
| full, 900 cap | 44 | 42 | 594 | 26155 | 214 | 14.99 |

Against whole-table operation at 160 tokens, complete ordinary reading gained 27 and lost 3 model/question pairs. The paired difference was +37.5 percentage points, with a 95% source-clustered bootstrap interval from +21.9 to +53.1 points.

Against whole-table operation at 900 tokens, complete ordinary reading gained 8 and lost 6 model/question pairs. The paired difference was +3.1 percentage points, with a 95% source-clustered bootstrap interval from -7.8 to +15.6 points.

[Paired results, all controls and resource costs](native-table-ordinary-5k/paired-to-native.json) · [Full-table-only grades and limitations](ordinary-full-tables.md)
