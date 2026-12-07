# Do original paragraph and turn boundaries improve retrieval on unseen files?

Each question searches its original file. The study uses exact source receipts and human-published evidence locations. Each family has a different primary endpoint. Articles use the original answer string. Research papers use an entire set of human-highlighted evidence. Meetings use the fraction of annotated discussion intervals receiving at least 40 original content tokens, or the whole interval if shorter.

| Family | Files | Queries | Keyed primary | Original source tokens | Original units | Displaced cuts still matching |
| --- | --- | --- | --- | --- | --- | --- |
| squad | 32 | 128 | 128 | 180361 | 1233 | 20/1201 |
| qasper | 32 | 84 | 69 | 218303 | 2878 | 49/2846 |
| qmsum | 24 | 94 | 94 | 389447 | 14007 | 876/13983 |

## squad

| Reader | A at 900 | B at 900 | Combined at 160 / 450 / 900 | Mean tokens, 900 | Median local ms, 900 |
| --- | --- | --- | --- | --- | --- |
| flat85 | 0.98438 | 0.96875 | 0.80469 / 0.9375 / 0.97656 | 896.68 | 36.36 |
| flat190 | 0.92188 | 0.98438 | 0.82031 / 0.92188 / 0.95312 | 899.81 | 32.52 |
| near190 | 0.9375 | 0.98438 | 0.8125 / 0.89844 / 0.96094 | 899.78 | 36.85 |
| flat425 | 0.9375 | 0.95312 | 0.78125 / 0.82031 / 0.94531 | 893.18 | 60.87 |
| near425 | 0.875 | 0.95312 | 0.78125 / 0.8125 / 0.91406 | 900 | 29.51 |
| paragraph | 0.98438 | 1 | 0.89844 / 0.97656 / 0.99219 | 899.17 | 35.83 |
| shifted | 0.95312 | 0.98438 | 0.85156 / 0.9375 / 0.96875 | 899.6 | 44.41 |
| uniform | 0.90625 | 0.95312 | 0.77344 / 0.90625 / 0.92969 | 898.82 | 37.25 |
| bundle | 0.98438 | 1 | 0.89844 / 0.97656 / 0.99219 | 899.35 | 23.71 |
| bundleShifted | 0.90625 | 1 | 0.83594 / 0.92188 / 0.95312 | 899.45 | 23.3 |

| Original paragraphs/turns compared with | Change, pp | Paired gains / losses | 95% source-cluster interval, pp |
| --- | --- | --- | --- |
| shifted | 2.34 | 3 / 0 | [0.0, 5.47] |
| uniform | 6.25 | 8 / 0 | [2.34, 10.94] |
| flat85 | 1.56 | 3 / 1 | [-1.56, 4.69] |
| flat190 | 3.91 | 5 / 0 | [0.78, 7.03] |
| near190 | 3.12 | 4 / 0 | [0.78, 6.25] |
| flat425 | 4.69 | 6 / 0 | [0.78, 9.38] |
| near425 | 7.81 | 10 / 0 | [3.91, 12.5] |

## qasper

| Reader | A at 900 | B at 900 | Combined at 160 / 450 / 900 | Mean tokens, 900 | Median local ms, 900 |
| --- | --- | --- | --- | --- | --- |
| flat85 | 0.25 | 0.24242 | 0.07246 / 0.14493 / 0.24638 | 898 | 25.25 |
| flat190 | 0.30556 | 0.30303 | 0.11594 / 0.23188 / 0.30435 | 900 | 23.79 |
| near190 | 0.30556 | 0.27273 | 0.11594 / 0.18841 / 0.28986 | 900 | 26.15 |
| flat425 | 0.27778 | 0.36364 | 0.05797 / 0.14493 / 0.31884 | 892.42 | 44.16 |
| near425 | 0.27778 | 0.36364 | 0.05797 / 0.14493 / 0.31884 | 900 | 23.17 |
| paragraph | 0.55556 | 0.48485 | 0.11594 / 0.30435 / 0.52174 | 898.43 | 29.32 |
| shifted | 0.36111 | 0.21212 | 0.10145 / 0.17391 / 0.28986 | 898.77 | 27.78 |
| uniform | 0.38889 | 0.30303 | 0.05797 / 0.15942 / 0.34783 | 897.93 | 27.51 |
| bundle | 0.38889 | 0.51515 | 0.08696 / 0.24638 / 0.44928 | 899.56 | 24.17 |
| bundleShifted | 0.25 | 0.33333 | 0.04348 / 0.18841 / 0.28986 | 898.18 | 26.62 |

| Original paragraphs/turns compared with | Change, pp | Paired gains / losses | 95% source-cluster interval, pp |
| --- | --- | --- | --- |
| shifted | 23.19 | 18 / 2 | [12.5, 34.62] |
| uniform | 17.39 | 17 / 5 | [3.03, 32.86] |
| flat85 | 27.54 | 21 / 2 | [17.14, 37.5] |
| flat190 | 21.74 | 17 / 2 | [10.0, 32.88] |
| near190 | 23.19 | 17 / 1 | [12.5, 33.78] |
| flat425 | 20.29 | 18 / 4 | [7.25, 34.72] |
| near425 | 20.29 | 21 / 7 | [5.71, 35.71] |

## qmsum

| Reader | A at 900 | B at 900 | Combined at 160 / 450 / 900 | Mean tokens, 900 | Median local ms, 900 |
| --- | --- | --- | --- | --- | --- |
| flat85 | 0.82609 | 0.70833 | 0.46809 / 0.69681 / 0.76596 | 899.93 | 32.56 |
| flat190 | 0.82609 | 0.77083 | 0.48936 / 0.68085 / 0.79787 | 900 | 30.51 |
| near190 | 0.78261 | 0.77083 | 0.48936 / 0.52128 / 0.7766 | 900 | 28.22 |
| flat425 | 0.71739 | 0.6875 | 0.51596 / 0.57979 / 0.70213 | 891.78 | 34.87 |
| near425 | 0.66304 | 0.5625 | 0.51596 / 0.57979 / 0.6117 | 900 | 25.08 |
| paragraph | 0.79348 | 0.625 | 0.38298 / 0.60106 / 0.70745 | 897.21 | 33.4 |
| shifted | 0.73913 | 0.64583 | 0.3617 / 0.55319 / 0.69149 | 897.4 | 32.67 |
| uniform | 0.73913 | 0.60417 | 0.29787 / 0.48936 / 0.67021 | 896.68 | 37.24 |
| bundle | 0.82609 | 0.6875 | 0.41489 / 0.64894 / 0.75532 | 899.3 | 31.41 |
| bundleShifted | 0.86957 | 0.77083 | 0.46277 / 0.67553 / 0.81915 | 899.35 | 30.84 |

| Original paragraphs/turns compared with | Change, pp | Paired gains / losses | 95% source-cluster interval, pp |
| --- | --- | --- | --- |
| shifted | 1.6 | 7 / 5 | [-5.32, 8.51] |
| uniform | 3.72 | 8 / 4 | [-5.21, 12.11] |
| flat85 | -5.85 | 2 / 8 | [-11.83, 0.0] |
| flat190 | -9.04 | 4 / 12 | [-16.15, -2.15] |
| near190 | -6.91 | 5 / 11 | [-14.52, 0.0] |
| flat425 | 0.53 | 9 / 9 | [-8.95, 10.22] |
| near425 | 9.57 | 16 / 7 | [0.0, 18.95] |

All ordinary readers use the same hybrid ranker and budget. Displaced units have the exact same word-length distribution as their respective genuine units and preserve every source word, in order. The uniform-length control has the same number of units. Travel through the original library, answer generation, and financial cost were outside this local source test. Timing includes one local query embedding, the indices used by each method, and original text packing. Closely located ordinary answer strings are a weaker requirement than complete scientific highlights or recall of a meeting topic. See the JSON for secondary sentence, paragraph and actual discussion-content coverage.

## What changed on 64 further research papers

Two independently frozen sets of 32 previously unused papers weakened the initial result. Of 64 original questions, 47 had a complete locatable highlight set. Authored paragraphs returned all the marked evidence on 20/47. Moving the same word-length cuts produced 13/47, a difference of 7 wins and 0 losses, or +14.9 percentage points with a 95% paper interval from +6.4 to +25.5. Ordinary 425-token passages reached 16/47, their neighbors reached 15/47, and 190-token passages with neighbors also reached 20/47. The two halves favored paragraphs over shifted cuts separately, 10 vs 5 and 10 vs 8. The comparison with flat 425 changed direction, 10 vs 4 and 10 vs 12.

Of 34 genuinely extractive questions, the paragraph reader returned an entire published answer alternative on 16. Shifted cuts reached 17, flat 425 reached 14, nearby 425 reached 13, and the three ordinary short-passage controls each reached 19. Among 19 questions with a complete proof made up of highlights occupying at most half their original paragraph, paragraphs and nearby 425 each reached 10. QASPER's paragraph-level evidence collection matters when interpreting a win on the marked passages. The strongest conventional reader matched those passages just as often and exposed more literal answer alternatives on these fresh files.

All 64 questions remain in the separately metered two-model answer comparison, including eight publisher-abstention-only cases and three where annotators disagreed about answerability. The primary human question is whether a model can use, cite and support an answer from the original source. The corrected source comparison and source validity audit describe different parts of that question. 64-paper source results Independent reference audit
