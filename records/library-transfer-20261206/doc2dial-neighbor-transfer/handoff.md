# Supported answers on unseen government guidance

Two models answered 64 original questions across four libraries containing 168 distinct original articles. Each model received one 300-token opening, including its source citations. The first questions came from Social Security and Veterans Affairs. The independent transfer used the same frozen readers on NY DMV and federal student-aid documents. Both models could cite only the source text they received. The two blind reviews ran as independent sessions of the stronger model. A third session resolved disagreements. [Selection and cost controls](source-comparison.md) · [Frozen independent protocol](../doc2dial-agency-replication/protocol.md)

| Reader | Initial SSA / VA | Independent DMV / student aid | Pooled fully supported | Pooled correct | Average provider tokens | Median answer seconds |
|---|---:|---:|---:|---:|---:|---:|
| Authored section | 54/64 | 38/64 | 92/128 | 99/128 | 12,860 | 18.90 |
| Shifted section boundaries | 45/64 | 34/64 | 79/128 | 93/128 | 12,874 | 18.75 |
| 125-token passage | 46/64 | 39/64 | 85/128 | 97/128 | 12,854 | 20.50 |
| 125-token passage + neighbor | 46/64 | 35/64 | 81/128 | 93/128 | 12,841 | 14.65 |
| 190-token passage + neighbor | 40/64 | 39/64 | 79/128 | 87/128 | 12,877 | 17.51 |
| 500-token passage | 34/64 | 28/64 | 62/128 | 67/128 | 12,882 | 19.54 |

## Size and direction of the effect

Each entry gives the percentage-point change in fully supported answers when switching to authored sections, with a 95% interval from resampling articles within agency. Both models for a question stay together. Original comparator answers for four readers were reused by exact physical prompt and verified receipt, so shared-machine timings are less comparable on the initial cohort. All six new-agency readers were collected in balanced order. [Full paired estimates](native-results.json)

| Comparator | Initial SSA / VA | Independent DMV / student aid | All questions |
|---|---:|---:|---:|
| Shifted section boundaries | +14.1 [-1.6, +28.1] | +6.2 [-10.9, +23.4] | +10.2 [-1.6, +21.1] |
| 125-token passage | +12.5 [+0.0, +25.0] | -1.6 [-18.8, +15.6] | +5.5 [-4.7, +15.6] |
| 125-token passage + neighbor | +12.5 [-3.1, +26.6] | +4.7 [-12.5, +21.9] | +8.6 [-3.1, +19.5] |
| 190-token passage + neighbor | +21.9 [+4.7, +39.1] | -1.6 [-15.6, +12.5] | +10.2 [-1.6, +21.1] |
| 500-token passage | +31.2 [+12.5, +50.0] | +15.6 [-1.6, +31.2] | +23.4 [+10.9, +35.2] |

On the new agencies, the provider took 412 physical attempts to return 384 answers. All six methods finished on the first attempt for 49 of 64 paired question/model cases. Including the time in failed provider commands, the median / 95th-percentile answer times were 19.5 / 304.1 s for authored section, 23.2 / 181.1 s for 125-token passage + neighbor, 18.6 / 215.4 s for 190-token passage + neighbor, 16.8 / 183.3 s for 125-token passage. Host load and provider throttling affected those comparisons. [Answer-attempt timings and the paired first-attempt-only sensitivity](provider-attempt-cost-new.json)

## Model, agency and source quality

| Cohort | Authored section | 125-token passage | 125-token passage + neighbor | 190-token passage + neighbor |
|---|---:|---:|---:|---:|
| Initial, smaller model | 24/32 | 19/32 | 20/32 | 18/32 |
| Initial, stronger model | 30/32 | 27/32 | 26/32 | 22/32 |
| Independent, smaller model | 18/32 | 16/32 | 12/32 | 17/32 |
| Independent, stronger model | 20/32 | 23/32 | 23/32 | 22/32 |
| Social Security | 26/32 | 21/32 | 24/32 | 17/32 |
| Veterans Affairs | 28/32 | 25/32 | 22/32 | 23/32 |
| NY DMV | 17/32 | 18/32 | 16/32 | 18/32 |
| Federal student aid | 21/32 | 21/32 | 19/32 | 21/32 |
| Initial source-valid questions, first audit | 30/34 | 25/34 | 27/34 | 23/34 |
| Independent source-valid questions, first audit | 14/28 | 16/28 | 15/28 | 15/28 |
| Independent source-valid questions, second audit | 13/22 | 14/22 | 12/22 | 11/22 |
| Explicitly anchored wording, all agencies | 39/46 | 38/46 | 30/46 | 32/46 |
| Ambiguous wording, all agencies | 45/66 | 39/66 | 42/66 | 37/66 |
| Requires supplied file or context, all agencies | 8/16 | 8/16 | 9/16 | 10/16 |
| Independent set excluding the two related license articles | 36/60 | 35/60 | 32/60 | 35/60 |

The two related license articles share paragraphs on residence and suspensions, and their questions ask about different subjects. Alternate clustered estimates and every original question remain available. Overlap inspection · [All subgroup and linked-article estimates](native-results.json)

## What produced a change

- Independent, studentaid. Both models gained support with sections on “Hello, what is the federal grant please?”
- Independent, dmv. Both models lost support with sections on “Hello there. How are you doing? I need some help with scheduling my road test. Can you assist me?”
- Initial, va. Both models gained support with sections on “Can you help me get information for the Premium Waiver for policyholders who are totally disabled?”
- Initial, va. Both models lost support with sections on “Are there Resources and support outside VA”

The example rule chooses one case in each direction per cohort where both models agree, prioritizing good original reference support and an anchored question. Each example includes both packets, four answers and the judges’ reasons. Full paired examples and every question-level comparison

[Source-only comparisons, true reading costs and local storage](source-comparison.md) · Original six-reader answer receipts · Independent six-reader answer receipts
