# Held-out original paragraph and speaker-turn test

The study used 88 previously unused original files and 306 human questions. Article answer spans, research paper highlights and meeting discussion coverage are three distinct measures of source recall. All readers use identical source citations, document scope and budgets. The source-token regression was fixed in a separately sealed evaluator before any results were scored. Every source receipt is replayed.

| Family | Files | Queries | Primary-keyed | Total source tokens | Physical units |
| --- | --- | --- | --- | --- | --- |
| squad | 32 | 128 | 128 | 180361 | 1233 |
| qasper | 32 | 84 | 69 | 218303 | 2878 |
| qmsum | 24 | 94 | 94 | 389447 | 14007 |

## squad

| Reader | A at 900 | B at 900 | Primary at 160 / 450 / 900 | Mean source tokens, 900 | Median local ms, 900 |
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

| Original paragraphs/turns compared with | Change, pp | Question gains / losses | 95% source-cluster interval |
| --- | --- | --- | --- |
| shifted | 2.34 | 3 / 0 | [0.0, 5.47] |
| uniform | 6.25 | 8 / 0 | [2.34, 10.94] |
| flat85 | 1.56 | 3 / 1 | [-1.56, 4.69] |
| flat190 | 3.91 | 5 / 0 | [0.78, 7.03] |
| near190 | 3.12 | 4 / 0 | [0.78, 6.25] |
| flat425 | 4.69 | 6 / 0 | [0.78, 9.38] |
| near425 | 7.81 | 10 / 0 | [3.91, 12.5] |

## qasper

| Reader | A at 900 | B at 900 | Primary at 160 / 450 / 900 | Mean source tokens, 900 | Median local ms, 900 |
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

| Original paragraphs/turns compared with | Change, pp | Question gains / losses | 95% source-cluster interval |
| --- | --- | --- | --- |
| shifted | 23.19 | 18 / 2 | [12.5, 34.62] |
| uniform | 17.39 | 17 / 5 | [3.03, 32.86] |
| flat85 | 27.54 | 21 / 2 | [17.14, 37.5] |
| flat190 | 21.74 | 17 / 2 | [10.0, 32.88] |
| near190 | 23.19 | 17 / 1 | [12.5, 33.78] |
| flat425 | 20.29 | 18 / 4 | [7.25, 34.72] |
| near425 | 20.29 | 21 / 7 | [5.71, 35.71] |

## qmsum

| Reader | A at 900 | B at 900 | Primary at 160 / 450 / 900 | Mean source tokens, 900 | Median local ms, 900 |
| --- | --- | --- | --- | --- | --- |
| flat85 | 0.86957 | 0.70833 | 0.47872 / 0.71809 / 0.78723 | 899.93 | 32.56 |
| flat190 | 0.82609 | 0.77083 | 0.48936 / 0.68085 / 0.79787 | 900 | 30.51 |
| near190 | 0.78261 | 0.77083 | 0.48936 / 0.52128 / 0.7766 | 900 | 28.22 |
| flat425 | 0.71739 | 0.6875 | 0.53723 / 0.59043 / 0.70213 | 891.78 | 34.87 |
| near425 | 0.66304 | 0.5625 | 0.53723 / 0.59043 / 0.6117 | 900 | 25.08 |
| paragraph | 0.79348 | 0.625 | 0.39362 / 0.6117 / 0.70745 | 897.21 | 33.4 |
| shifted | 0.73913 | 0.6875 | 0.37234 / 0.56383 / 0.71277 | 897.4 | 32.67 |
| uniform | 0.73913 | 0.60417 | 0.30851 / 0.52128 / 0.67021 | 896.68 | 37.24 |
| bundle | 0.82609 | 0.6875 | 0.41489 / 0.64894 / 0.75532 | 899.3 | 31.41 |
| bundleShifted | 0.86957 | 0.77083 | 0.46277 / 0.67553 / 0.81915 | 899.35 | 30.84 |

| Original paragraphs/turns compared with | Change, pp | Question gains / losses | 95% source-cluster interval |
| --- | --- | --- | --- |
| shifted | -0.53 | 5 / 5 | [-7.45, 6.45] |
| uniform | 3.72 | 8 / 4 | [-5.21, 12.11] |
| flat85 | -7.98 | 2 / 10 | [-14.89, -1.06] |
| flat190 | -9.04 | 4 / 12 | [-16.15, -2.15] |
| near190 | -6.91 | 5 / 11 | [-14.52, 0.0] |
| flat425 | 0.53 | 9 / 9 | [-8.95, 10.22] |
| near425 | 9.57 | 16 / 7 | [0.0, 18.95] |

SQuAD checks for the published short answer at its source position. QASPER checks a complete human highlight set. QMSum measures how many human-marked discussion intervals receive forty original content tokens, or the complete interval if shorter, excluding speaker labels. Outcomes JSON also preserves SQuAD sentence and paragraph, QASPER paragraph, and QMSum discussion-text coverage.

The test measures local retrieval. None of these results are final-answer accuracy. Each reader's evidence allowance includes original citation overhead. Measurements reflect cached local CPU model weights and concurrent independent corpus runs. Source files are selected benchmark populations.

## What changed on 64 further research papers

Two independently frozen sets of 32 previously unused papers weakened the initial result. Of 64 original questions, 47 had a complete locatable highlight set. Authored paragraphs returned all the marked evidence on 20/47. Moving the same word-length cuts produced 13/47, a difference of 7 wins and 0 losses, or +14.9 percentage points with a 95% paper interval from +6.4 to +25.5. Ordinary 425-token passages reached 16/47, their neighbors reached 15/47, and 190-token passages with neighbors also reached 20/47. The two halves favored paragraphs over shifted cuts separately, 10 vs 5 and 10 vs 8. The comparison with flat 425 changed direction, 10 vs 4 and 10 vs 12.

Of 34 genuinely extractive questions, the paragraph reader returned an entire published answer alternative on 16. Shifted cuts reached 17, flat 425 reached 14, nearby 425 reached 13, and the three ordinary short-passage controls each reached 19. Among 19 questions with a complete proof made up of highlights occupying at most half their original paragraph, paragraphs and nearby 425 each reached 10. QASPER's paragraph-level evidence collection matters when interpreting a win on the marked passages. The strongest conventional reader matched those passages just as often and exposed more literal answer alternatives on these fresh files.

All 64 questions remain in the separately metered two-model answer comparison, including eight publisher-abstention-only cases and three where annotators disagreed about answerability. The primary human question is whether a model can use, cite and support an answer from the original source. The corrected source comparison and source validity audit describe different parts of that question. 64-paper source results Independent reference audit

## What actually happened to the answers

On 64 independent research papers, two models independently answered each original human question using each of four readers. At the same 900-token allowance, the original paragraphs produced 82 fully supported answers in 128 model/question pairs. Matching their lengths while moving their boundaries produced 92, ordinary 425-token passages produced 85, and 425-token passages with neighbors produced 77. The original paragraphs gained seven answers and lost seventeen against displaced boundaries. Their difference was −7.8 percentage points, with a paper-grouped 95% interval from −15.6 to 0.0. Against flat passages the difference was −2.3 points, with an interval from −12.5 to +7.0.

The two tiers individually scored 37/64 and 45/64 with original paragraphs, and 42/64 and 50/64 with displaced ones. Median end-to-end time was 7.04 and 7.85 seconds for original paragraphs, versus 7.74 and 6.95 seconds for flat passages. Mean model input was about 12,254 and 14,304 tokens with paragraphs, including cached instructions and other host context. Flat passages used about 12,250 and 14,300. All arms returned about 894–900 source tokens. Across the 512 answers, two blind reviews and adjudication accepted semantically adequate alternate evidence. Forty-six displaced-boundary answers had valid original support even though the opening lacked a complete publisher-highlighted paragraph, compared with 26 such original-paragraph answers. Improving recovery of the benchmark’s paragraph annotations did not produce a reliable gain in final accuracy, speed, or input cost. Full paired answers, timing, and quota records
