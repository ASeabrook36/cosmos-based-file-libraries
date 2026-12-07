# Do ingestion descriptions find more evidence in unfamiliar libraries?

On two standalone whole libraries, the reader ranked short source ranges using both original text and descriptions generated during ingestion. It returned up to six affordable original excerpts immediately. The strongest controls changed only the indexed text of the same ranges, or combined raw short and long passages under the exact token allowance the candidate used for each question.

All source locations, retrieval code, questions, comparisons and the promotion rule were locked before either new candidate result was seen. Source sufficiency counts below have two independent definitions. The original keys sometimes omitted source coordinates. The second source-only audit separately located complete proofs and their alternatives. Each denominator is the number of questions with a usable key.

## U1

72 files and 29 whole-library questions.

| Source delivery | Original keys complete | Independent proofs complete | Original tokens, mean |
| --- | ---: | ---: | ---: |
| Rank original ranges using search descriptions | 13/16 | 17/28 | 675.1 |
| Rank the same ranges using literal source | 12/16 | 15/28 | 695.1 |
| 190-token passages, matched budget | 12/16 | 15/28 | 664.2 |
| Passages with neighboring text, matched budget | 12/16 | 16/28 | 664.2 |
| 425-token passages, matched budget | 12/16 | 15/28 | 665 |
| Short and long passages, matched budget | 11/16 | 15/28 | 658.9 |
| 190-token passages at the full 900-token cap | 14/16 | 17/28 | 887.3 |
| Passages with nearby text at the full 900-token cap | 14/16 | 18/28 | 887 |
| 425-token passages at the full 900-token cap | 13/16 | 19/28 | 889.8 |
| 425-token passages with a full neighbor at the full 900-token cap | 14/16 | 20/28 | 888.3 |
| Short and long passages at the full 900-token cap | 14/16 | 18/28 | 888.3 |

Paired gains and losses show when the description-based index supplied all the evidence on a question and the comparison did not, and vice versa.

| Control | Original key gains / losses | Independent proof gains / losses |
| --- | ---: | ---: |
| Rank the same ranges using literal source | 1 / 0 | 2 / 0 |
| Short and long passages, matched budget | 4 / 2 | 4 / 2 |

At a common 900-token ceiling, serial warm local lookup took 10.90 ms at the median for ranked ranges and 13.73 ms for mixed raw passages. Their FTS5 and vector indexes used 13.02 and 9.60 MB, respectively. Creating the catalogue took 153 model calls and 2,565,982 total provider tokens.

[Frozen source results](menu-transfer-u1/source-coverage.json) · [Independent complete proofs](menu-transfer-u1/independent-proof-coverage.json) · [Serving speed and storage](menu-transfer-u1/single-return-cost.json)

## U2

71 files and 35 whole-library questions.

| Source delivery | Original keys complete | Independent proofs complete | Original tokens, mean |
| --- | ---: | ---: | ---: |
| Rank original ranges using search descriptions | 18/20 | 24/35 | 667.7 |
| Rank the same ranges using literal source | 13/20 | 20/35 | 688.3 |
| 190-token passages, matched budget | 14/20 | 21/35 | 654.7 |
| Passages with neighboring text, matched budget | 17/20 | 21/35 | 655.7 |
| 425-token passages, matched budget | 15/20 | 20/35 | 657.1 |
| Short and long passages, matched budget | 16/20 | 23/35 | 654.9 |
| 190-token passages at the full 900-token cap | 15/20 | 22/35 | 888.4 |
| Passages with nearby text at the full 900-token cap | 18/20 | 22/35 | 887.8 |
| 425-token passages at the full 900-token cap | 17/20 | 23/35 | 891.0 |
| 425-token passages with a full neighbor at the full 900-token cap | 17/20 | 22/35 | 890.9 |
| Short and long passages at the full 900-token cap | 18/20 | 24/35 | 887.9 |

Paired gains and losses show when the description-based index supplied all the evidence on a question and the comparison did not, and vice versa.

| Control | Original key gains / losses | Independent proof gains / losses |
| --- | ---: | ---: |
| Rank the same ranges using literal source | 5 / 0 | 4 / 0 |
| Short and long passages, matched budget | 4 / 2 | 3 / 2 |

At a common 900-token ceiling, serial warm local lookup took 38.54 ms at the median for ranked ranges and 61.01 ms for mixed raw passages. Their FTS5 and vector indexes used 14.18 and 10.46 MB, respectively. Creating the catalogue took 160 model calls and 2,705,326 total provider tokens.

[Frozen source results](menu-transfer-u2/source-coverage.json) · [Independent complete proofs](menu-transfer-u2/independent-proof-coverage.json) · [Serving speed and storage](menu-transfer-u2/single-return-cost.json)

## Preregistered decision

Across the 63 questions with independently located complete proofs, description-ranked ranges covered 41 at roughly 671 original tokens a question. The same raw ranges indexed without the notes covered 35, and matched-budget short/long passages covered 38. At the full 900-token ceiling, 425-token passages, 425-token passages with their neighbors, and mixed short/long passages each covered 42. The source result points to a context-size tradeoff. Measured answering accuracy and amortized costs determine whether that tradeoff is worthwhile.

The source candidate **passed** its prespecified screen. The rule required a positive pooled original-key gain against both primary controls and at most one net loss on each panel against either control. All answers, including questions missing a source-coordinate key, belong in the separate native correctness and citation test.

Frozen study design · Paired promotion decision
