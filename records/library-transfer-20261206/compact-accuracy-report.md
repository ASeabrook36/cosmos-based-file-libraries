# Compact evidence transfer

The compact reader takes up to ten independently located units from the structural ranking. It brings the original column headers or section labels and groups excerpts in source order under their original filenames. Each model answered using only one search packet. Two independent blind reviews graded each distinct case, with a third deciding disagreements.

## Unscoped mixed library

12 source documents, 39,461 words, 387 passage windows and 963 authored units. Both models answered 36 questions across six source families. Auditing the rendered output matched all 565 atomic slices to their original document under 528 visible location labels.

| Reader | Evidence tokens per question | Luna fully supported | Sol fully supported | Luna provider tokens | Sol provider tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Passages | 888 | 23/36 | 25/36 | 12,368 | 14,450 |
| Passages with neighbors | 888 | 22/36 | 25/36 | 12,364 | 14,453 |
| Full structure | 889 | 30/36 | 31/36 | 12,356 | 14,441 |
| Ten source units | 722 | 26/36 | 31/36 | 12,535 | 14,270 |

The following controls received a separate cap for each question, equal to the compact reader’s actual source-token count for that question. All token means include source labels.

| Matched control | Mean evidence tokens | Luna fully supported | Sol fully supported | Paired change with compact, pp | 95% cluster interval, pp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Passages | 714 | 21/36 | 24/36 | +16.7 | +5.6 to +29.2 |
| Passages with neighbors | 710 | 18/36 | 24/36 | +20.8 | +8.3 to +33.3 |
| Full structure | 708 | 22/36 | 29/36 | +8.3 | +2.8 to +13.9 |

Full-budget comparisons, both tiers combined

| Comparator | Compact wins | Compact losses | Change, pp | 95% cluster interval, pp |
| --- | ---: | ---: | ---: | ---: |
| Passages | 11 | 2 | +12.5 | +1.4 to +23.6 |
| Passages with neighbors | 12 | 2 | +13.9 | +4.2 to +25.0 |
| Full structure | 1 | 5 | -5.6 | -12.5 to +0.0 |

Differences are percentage points in fully supported answers. The intervals resample questions in the mixed library and source documents in the named-file library within each family, keeping the two model answers together.

The full structural packet averaged 889 source tokens. Stopping at ten units used 781. Sharing repeated source labels brought that to 722.

Median local search time in four serial counterbalanced passes was 3.55 ms for passages, 3.76 ms for passages with neighbors, 5.38 ms for full structure, 4.91 ms for ten source units. Every warm search reproduced its sealed source packet exactly.

[Paired results, family breakdowns, tokens and blind review counts](compact-primary/compact-comparison.json)

## Published named-file library

24 source documents, 62,248 words, 609 passage windows and 973 authored units. Both models answered 48 questions across six source families. Auditing the rendered output matched all 1,149 atomic slices to their original document under 314 visible location labels.

| Reader | Evidence tokens per question | Luna fully supported | Sol fully supported | Luna provider tokens | Sol provider tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Passages | 887 | 26/48 | 39/48 | 12,392 | 14,503 |
| Passages with neighbors | 888 | 24/48 | 37/48 | 12,391 | 14,500 |
| Full structure | 889 | 27/48 | 42/48 | 12,407 | 14,526 |
| Ten source units | 656 | 27/48 | 37/48 | 12,160 | 14,285 |

The following controls received a separate cap for each question, equal to the compact reader’s actual source-token count for that question. All token means include source labels.

| Matched control | Mean evidence tokens | Luna fully supported | Sol fully supported | Paired change with compact, pp | 95% cluster interval, pp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Passages | 646 | 27/48 | 34/48 | +3.1 | -7.3 to +13.5 |
| Passages with neighbors | 644 | 26/48 | 34/48 | +4.2 | -6.2 to +13.5 |
| Full structure | 644 | 30/48 | 37/48 | -3.1 | -9.4 to +4.2 |

Full-budget comparisons, both tiers combined

| Comparator | Compact wins | Compact losses | Change, pp | 95% cluster interval, pp |
| --- | ---: | ---: | ---: | ---: |
| Passages | 11 | 12 | -1.0 | -10.4 to +7.3 |
| Passages with neighbors | 15 | 12 | +3.1 | -8.3 to +14.6 |
| Full structure | 5 | 10 | -5.2 | -10.4 to +0.0 |

Differences are percentage points in fully supported answers. The intervals resample questions in the mixed library and source documents in the named-file library within each family, keeping the two model answers together.

An independent source audit flagged seven unsupported government reference answers and one underspecified government question. Excluding those eight leaves 40 questions per tier. Compact scored 25/40 on Luna and 34/40 on Sol. Flat scored 26/40 and 34/40 respectively. The full 48-question result above includes every prespecified question.

The full structural packet averaged 889 source tokens. Stopping at ten units used 768. Sharing repeated source labels brought that to 656.

Median local search time in four serial counterbalanced passes was 3.32 ms for passages, 3.60 ms for passages with neighbors, 5.36 ms for full structure, 4.56 ms for ten source units. Every warm search reproduced its sealed source packet exactly.

[Paired results, family breakdowns, tokens and blind review counts](compact-external-a/compact-comparison.json)

## Interpreting cost

Evidence tokens count rendered excerpts under cl100k_base. Provider tokens sum actual metered input and output, including the model’s standard Codex context. Cached input is a subset of input. Per-tier provider token details, physical grading overhead and source-token counts are available in the linked results. The quality trials reused identical baseline receipts across waves, so differences in their wall time also reflect service load. These are included-quota local prototypes. They provide no measurements of Azure request units or production dollar costs.
