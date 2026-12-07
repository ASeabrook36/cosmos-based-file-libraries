# What the models could prove from nine changed openings

**Ordinary passages produced nine fully supported official verdicts in 18 model answers. The reader that returned governing context produced five.** These nine claims were selected because the two readers disagreed on the source score at 900 tokens. They included all eight gains and the single loss among 192 natural claims. The result diagnoses how source scores can mislead a product decision. Its denominator is nine distinct claims, each answered by two models. Selection and preregistered protocol · [All paired answers, evidence and grades](paired.json)

| Outcome | Ordinary 190-token passages | Governing context |
|---|---:|---:|
| Published verdict matched | 11/18 | 7/18 |
| Published verdict matched and fully grounded | 9/18 | 5/18 |
| Verdict and rationale justified by the supplied evidence, including warranted abstentions | 14/18 | 14/18 |
| Answers declaring insufficient information | 5/18 | 10/18 |
| All cited quotations located in the named original source blocks | 18/18 | 18/18 |

The smaller model went from four fully supported verdicts to two. The larger went from five to three. Across the eight claims where structural context completed a publisher evidence set, fully supported verdicts went from 8/16 to 5/16. On the one claim that lost publisher evidence, they went from 1/2 to 0/2. Two independent judges assessed each answer’s citations and coverage with the source and claim in view. They agreed on both flags for 34/36 answers. A third assessment resolved the two disagreements. Full review ballots · Protocol and original quote audit

The clearest example asks whether the Central Oklahoma Bronchos moved from Independent to the MIAA in 2012. An ordinary passage showed the school, former conference and new conference together in one row. The structural opening showed the school alongside the new conference in one block and “Former conference” and “Independent” in another. Both models could locate every word but could no longer verify that the former conference belonged to that school. Both abstained. In another claim the ordinary passage showed Kenya’s county count and all three bank ownership percentages. The structural opening cut off the county count. A third case retained the correct golf verdict on both openings, but one model cited an incomplete event identification when the original row was broken up. Original returned texts · [Model quotations and reviewer reasons for each change](paired.json)

An audit across the full 192-claim source cohort found 48 claims that required multiple marked cells on one original row in every official alternative. At 900 tokens the ordinary reader showed the original run connecting those fields on 32/48, versus 3/48 for governing context. Of the nine cases with native answers, these three eligible table claims account for the entire four-answer difference in fully supported verdicts. [All article and table coordinates](../claim-evidence-row-continuity/readout.md)

Both methods averaged 900 displayed source tokens. The full provider totals averaged 13,647 tokens for ordinary passages and 13,651 for governing context. Median answer latency was 8.5 and 9.8 seconds respectively, with 95th percentiles of 54.5 and 57.7 seconds. Each answer needed one physical attempt. The shared included account moved from 59% to 62% used while this and other trials ran. These 36 calls do not establish a systematic latency difference. [Resource breakdown](paired.json) · Included-quota observations
