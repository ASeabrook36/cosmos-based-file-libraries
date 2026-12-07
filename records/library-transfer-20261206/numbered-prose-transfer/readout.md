# Printed outline numbers in unfamiliar agreement transcriptions

The two disjoint halves contain 64 agreements, 100,879 words and 1088 pairs of original expert hypotheses and files. The parser found a sustained source-printed ordinal sequence in 44 files. All other cases use the identical flat 125-token fallback. The release's class counts were {'NotMentioned': 417, 'Entailment': 557, 'Contradiction': 114}. Only positive marked evidence has a location. The source check reopens each original span and replays the hashed rendered receipt.

## Retrieval at 900 rendered tokens

| Reader | A any / all | B any / all | Combined keyed | Combined mean marked coverage | Mean source tokens | Median local ms |
| --- | --- | --- | --- | --- | --- | --- |
| flat125 | 299 / 235 | 274 / 208 | 671 | 0.7617 | 878.0 | 7.39 |
| near125 | 300 / 234 | 286 / 226 | 671 | 0.7839 | 879.1 | 7.4 |
| flat425 | 310 / 263 | 281 / 240 | 671 | 0.8167 | 868.1 | 6.35 |
| near425 | 311 / 274 | 276 / 247 | 671 | 0.828 | 872.8 | 5.66 |
| numbered | 317 / 276 | 287 / 264 | 671 | 0.854 | 880.0 | 7.03 |
| shifted | 292 / 233 | 273 / 215 | 671 | 0.7599 | 880.2 | 6.83 |
| shiftedLines | 320 / 271 | 296 / 259 | 671 | 0.8571 | 879.8 | 6.71 |

## Paired change in the fraction of complete publisher-marked spans

| Control | Budget | A change, pp | B change, pp | Combined change, pp | 95% by file | 95% by hypothesis |
| --- | --- | --- | --- | --- | --- | --- |
| flat125 | 450 | 14.05 | 13.25 | 13.66 | [10.21, 17.31] | [9.48, 18.03] |
| near125 | 450 | 8.35 | 7.94 | 8.15 | [5.22, 11.16] | [4.97, 11.51] |
| flat425 | 450 | 8.09 | 11.82 | 9.9 | [5.67, 14.01] | [5.67, 13.95] |
| near425 | 450 | 8.09 | 11.82 | 9.9 | [5.67, 14.01] | [5.67, 13.95] |
| shifted | 450 | 15.25 | 13.57 | 14.43 | [10.18, 18.76] | [10.81, 18.31] |
| shiftedLines | 450 | 1.14 | 0.09 | 0.63 | [-2.34, 3.57] | [-1.44, 2.81] |
| flat125 | 900 | 8.07 | 10.45 | 9.23 | [5.99, 12.6] | [6.47, 12.27] |
| near125 | 900 | 7.84 | 6.13 | 7.01 | [3.89, 10.16] | [3.89, 10.37] |
| flat425 | 900 | 2.9 | 4.61 | 3.73 | [1.1, 6.38] | [0.24, 6.9] |
| near425 | 900 | 1.03 | 4.27 | 2.6 | [-0.51, 5.75] | [-0.29, 5.6] |
| shifted | 900 | 9.73 | 9.07 | 9.41 | [6.07, 12.97] | [6.66, 12.38] |
| shiftedLines | 900 | 0.19 | -0.83 | -0.3 | [-2.3, 1.65] | [-1.81, 1.38] |
| flat125 | 1200 | 7.9 | 8.9 | 8.39 | [5.75, 11.03] | [5.79, 11.05] |
| near125 | 1200 | 5.96 | 9.17 | 7.52 | [5.04, 10.06] | [5.78, 9.22] |
| flat425 | 1200 | 2.51 | 3.23 | 2.86 | [0.65, 4.97] | [-0.56, 5.91] |
| near425 | 1200 | 0.85 | 2.01 | 1.41 | [-0.58, 3.33] | [-1.83, 4.19] |
| shifted | 1200 | 7.86 | 9.34 | 8.58 | [5.5, 11.86] | [6.17, 11.17] |
| shiftedLines | 1200 | 0.52 | -0.03 | 0.25 | [-1.39, 1.79] | [-0.95, 1.35] |

The 17 question templates repeat for each agreement, so there are 64 source clusters and at most 17 hypothesis clusters. Intervals are separate one-way sensitivity estimates. Only the 900-token comparison was primary. Marked spans can supply multiple alternative explanations; all and any reflect different coverage thresholds. These numbers measure retrieval in a known agreement and cannot establish answer quality. The single-pass encoder was local and the run used no serving provider.
