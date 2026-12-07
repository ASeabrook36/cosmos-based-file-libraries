# Independent source grading of revision compression

Two models answered twelve previously unused questions from the larger 48-question compression study. Each domain contributed one question in each of six published categories. Before seeing retrieval results, an independent audit checked every benchmark reference against the original dated files. Eight references were supported as written, two needed a first-observed-snapshot qualification and two contained a materially misleading detail. Every count below includes 24 question-and-model outcomes per reader. Original-file audit

| Supplied evidence | Fully supported, source audit | Fully supported, official grading | Grounded including partial replies | Justified withholding | Median answer seconds | Mean provider tokens |
|---|---:|---:|---:|---:|---:|---:|
| Original passages | 9 | 12 | 21 | 16 | 7.6 | 14,516 |
| Passages with neighbors | 9 | 12 | 21 | 11 | 7.9 | 14,516 |
| Exact repeated words cited once | 7 | 11 | 19 | 16 | 7.6 | 14,157 |
| Repeated words omitted | 7 | 11 | 19 | 15 | 7.9 | 14,076 |
| Saved space filled with additional evidence | 7 | 10 | 19 | 15 | 9.0 | 14,543 |

Fully supported requires a complete substantive reply, factual agreement with the original sources and citations to the evidence the answering model actually received. A faithful partial answer can be grounded. A justified withholding can accompany a complete, properly qualified answer. The provider-token and time columns measure the answering call, including its instructions and reply. Review calls are separate. Frozen criteria and corrected source readings

| Reader | Source audit, legal / 12 | Software / 12 | Smaller model / 12 | Larger model / 12 | Paired gains / losses against original passages | 95% interval for change, percentage points |
|---|---:|---:|---:|---:|---:|---|
| Original passages | 3 | 6 | 4 | 5 | — | — |
| Passages with neighbors | 4 | 5 | 4 | 5 | 4 / 4 | -29.2, +29.2 |
| Exact repeated words cited once | 2 | 5 | 2 | 5 | 0 / 2 | -20.8, +0.0 |
| Repeated words omitted | 2 | 5 | 1 | 6 | 1 / 3 | -20.8, +0.0 |
| Saved space filled with additional evidence | 2 | 5 | 1 | 6 | 1 / 3 | -20.8, +0.0 |

Intervals resample whole questions within each domain and keep both answers to a question together. Twelve questions leave substantial uncertainty. The sample was allocated by published category. [Paired intervals and included-usage receipts](results.json)

The two flat-to-pointer losses both occurred on the smaller model. On the legal question, the compressed answer named paragraph 19 as the missing text behind an ellipsis. Its cited passage did not identify the missing paragraph. On the Kubernetes question, both replies found the weighted configuration by v1.33 and withheld a claim about its first release. Both received credit for factual correctness and citations. The flat reply explicitly named the missing interval and passed completeness by two votes to one. The two pointer reviewers judged the transition unresolved. This one outcome depends on how a bounded reply is graded. Blind votes and original wording

| Previously audited reference status | Source-audited supported replies by method, in table order | Official supported replies in the same order | Outcomes per method |
|---|---|---|---:|
| Supported as written | 6 / 8 / 5 / 4 / 4 | 6 / 10 / 5 / 6 / 5 | 16 |
| Snapshot scope needed | 1 / 0 / 0 / 1 / 1 | 2 / 0 / 2 / 1 / 1 | 4 |
| Materially misleading detail | 2 / 1 / 2 / 2 / 2 | 4 / 2 / 4 / 4 / 4 | 4 |

The 120 logical answers used 102 distinct native answer receipts. The independent blind grading used 102 distinct source-and-answer cards, 73 accepted grading batches, and third assessments on 12 cards. Every original grade is retained. Anonymous cards · Individual votes · Official grades
