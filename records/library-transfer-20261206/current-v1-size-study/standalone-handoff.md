# Changing the existing file-library chunk size

The local production parser and chunker were run at targets of 500 and 425 tokens with the same overlap of 50. Both indexes kept the source headings and the better-scoring adjacent chunk. Every question had the same 900-token evidence allowance. Two independent public samples supplied 64 human-written standalone questions in total, over 72 and 71 files. One question lacks a complete exact text source label. All 64 remain in the independently graded answer metric.

| Reader | Complete source / 63 | Smaller model supported | Stronger model supported |
| --- | --- | --- | --- |
| Actual 425/50 + neighbor | 42/63 | 44/64 | 50/64 |
| Actual 500/50 + neighbor | 35/63 | 34/64 | 47/64 |
| Ordinary 190 | 39/63 | 44/64 | 53/64 |
| Ordinary 190 + nearby text | 40/63 | 39/64 | 50/64 |
| Ordinary 425 + neighbor | 42/63 | 40/64 | 51/64 |

## Paired production result

| Panel | Tier | 425 vs 500 | Gains / losses | Net pp [95% source-cluster] | Mean full token delta | Median paired answer seconds delta |
| --- | --- | --- | --- | --- | --- | --- |
| U1 | luna | 20 vs 12 / 29 | 8 / 0 | 27.59 [12.0, 46.15] | 3.1 | -1.67 |
| U1 | sol | 21 vs 19 / 29 | 4 / 2 | 6.9 [-9.38, 24.0] | -16.4 | -1.04 |
| U2 | luna | 24 vs 22 / 35 | 4 / 2 | 5.71 [-8.11, 19.36] | -9.6 | 4.65 |
| U2 | sol | 29 vs 28 / 35 | 2 / 1 | 2.86 [-6.67, 12.5] | -3.5 | 1.8 |
| standalone U1+U2 | luna | 44 vs 34 / 64 | 12 / 2 | 15.62 [4.62, 27.14] | -3.8 | 1.77 |
| standalone U1+U2 | sol | 50 vs 47 / 64 | 6 / 3 | 4.69 [-4.41, 14.52] | -9.3 | 1.78 |

The smaller model improved more, particularly on the first sample. The stronger-model interval includes both a benefit and a loss. Both 425 and 500 copied source headings into the searchable text, so this comparison on its own cannot establish the benefit of heading metadata. Five questions had identical visible prompts at the two settings. Evaluators independently judged each answer against the evidence the model could actually see.

## Comparison with earlier ordinary readers

| Ordinary control | Tier | 425 vs ordinary / 64 | Gains / losses | Net pp [95% source-cluster] |
| --- | --- | --- | --- | --- |
| Ordinary 190 | luna | 44 vs 44 / 64 | 11 / 11 | 0 [-13.79, 14.71] |
| Ordinary 190 | sol | 50 vs 53 / 64 | 3 / 6 | -4.69 [-13.56, 4.76] |
| Ordinary 190 + nearby text | luna | 44 vs 39 / 64 | 10 / 5 | 7.81 [-4.84, 20.63] |
| Ordinary 190 + nearby text | sol | 50 vs 50 / 64 | 3 / 3 | 0 [-7.69, 7.58] |
| Ordinary 425 + neighbor | luna | 44 vs 40 / 64 | 11 / 7 | 6.25 [-6.35, 18.97] |
| Ordinary 425 + neighbor | sol | 50 vs 51 / 64 | 2 / 3 | -1.56 [-8.48, 4.92] |

## Serving cost

| Reader | Tier | Cases | Mean evidence tokens | Mean system + evidence + answer tokens | Median answer seconds |
| --- | --- | --- | --- | --- | --- |
| Actual 425/50 + neighbor | luna | 64 | 899.3 | 12361.7 | 85.04 |
| Actual 425/50 + neighbor | sol | 64 | 899.3 | 14445.8 | 76.98 |
| Actual 500/50 + neighbor | luna | 64 | 899.12 | 12365.5 | 82.23 |
| Actual 500/50 + neighbor | sol | 64 | 899.12 | 14455.1 | 79.61 |
| Ordinary 190 | luna | 64 | 887.88 | 12362.1 | 65.97 |
| Ordinary 190 | sol | 64 | 887.88 | 14445.0 | 66.57 |
| Ordinary 190 + nearby text | luna | 64 | 887.44 | 12351.1 | 67.8 |
| Ordinary 190 + nearby text | sol | 64 | 887.44 | 14442.3 | 68.62 |
| Ordinary 425 + neighbor | luna | 64 | 889.72 | 12356.6 | 68.79 |
| Ordinary 425 + neighbor | sol | 64 | 889.72 | 14464.2 | 70.25 |

Answer tokens include the entire native model input, cached input and output. The three ordinary arms were served from an earlier schedule, so their times include different background conditions. In a separate local replay the existing 500 and 425 settings took median 9.07 and 9.97 milliseconds per warmed query. Local index storage changed from 20,134,423 to 20,258,203 bytes across these six test libraries. This work used included Codex sessions and the local CPU encoder.

Individual paired results · Full native cost · [Index timing and size](physical-readout.md) · [Evidence budget](crossover/readout.md) · [Carried headings](headings/readout.md) · [Internal headings and repeated titles](headings/title-factor/readout.md)
