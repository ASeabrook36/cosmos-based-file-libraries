# Stronger passage baselines

The full structural reader competed with three passage-only indexes under the same 900-token ceiling. The competitors returned a large passage, a large passage with the better-matching adjacent passage, or a mix of short and long passages. They used the same local MiniLM encoder, BM25 index, original source lines, answer instructions and two model tiers as the structural reader.

The first panel was a post hoc stress test. The raw controls were then frozen before their developer opened the two independent panels. Every 425-token passage includes its entire source content in the lexical index and in the pooled embedding. Known-file comparisons use actual ranks within the one confirmed file after removing its title from the query.

## Original mixed library

12 files and 36 questions. Each answer was independently graded for correctness and supporting citations. Questions with no official source coordinates still contribute to the native answer results.

| Reader | Luna supported | Sol supported | All keyed quotes visible | Source tokens, mean | Warm local lookup, median ms | Standalone vectors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Passage 190 | 23/36 | 25/36 | 24/36 | 888 | — | — |
| Passage 190 with two nearby fragments | 22/36 | 25/36 | 24/36 | 888 | — | — |
| Full structure | 30/36 | 31/36 | 27/36 | 889 | 4.81 | 1,656 |
| Passage 425 | 20/36 | 26/36 | 27/36 | 889 | 3.02 | 161 |
| Passage 425 with full neighbor | 15/36 | 23/36 | 23/36 | 889 | 2.97 | 161 |
| Short and long raw passages | 29/36 | 30/36 | 28/36 | 887 | 3.74 | 756 |

Paired fully supported answers, structural reader against each stronger passage control

| Comparator | Structure wins | Structure losses | Difference, percentage points | 95% cluster interval |
| --- | ---: | ---: | ---: | ---: |
| Passage 425 | 17 | 2 | +20.8 | +9.7 to +33.3 |
| Passage 425 with full neighbor | 24 | 1 | +31.9 | +19.4 to +44.4 |
| Short and long raw passages | 3 | 1 | +2.8 | -2.8 to +9.7 |

[Paired outcomes, family breakdowns, token receipts and source scope](raw-primary/raw-comparison.json)

A separate source-only budget stress test used the original hybrid scores. At 300 rendered tokens, the 190-token passage index returned all keyed evidence on 19 questions, the structural index on 18, and the long/short multiscale control on 16. The denominator is 36 questions with source coordinates. These extra budgets were examined after the 900-token exposure results.

Source coverage budget curve · Fine-grained passage controls

## Independent whole-library questions

30 files and 34 questions. Each answer was independently graded for correctness and supporting citations. Questions with no official source coordinates still contribute to the native answer results.

| Reader | Luna supported | Sol supported | All keyed quotes visible | Source tokens, mean | Warm local lookup, median ms | Standalone vectors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Passage 190 | 26/34 | 25/34 | 24/34 | 889 | — | — |
| Passage 190 with two nearby fragments | 22/34 | 27/34 | 27/34 | 885 | — | — |
| Full structure | 26/34 | 27/34 | 22/34 | 888 | 5.02 | 1,847 |
| Adaptive reader | 22/34 | 27/34 | 22/34 | 735 | — | — |
| Passage 425 | 17/34 | 24/34 | 23/34 | 887 | 3.00 | 254 |
| Passage 425 with full neighbor | 14/34 | 21/34 | 22/34 | 888 | 3.13 | 254 |
| Short and long raw passages | 18/34 | 27/34 | 24/34 | 888 | 4.23 | 1,204 |

Paired fully supported answers, structural reader against each stronger passage control

| Comparator | Structure wins | Structure losses | Difference, percentage points | 95% cluster interval |
| --- | ---: | ---: | ---: | ---: |
| Passage 425 | 13 | 1 | +17.6 | +7.3 to +29.4 |
| Passage 425 with full neighbor | 19 | 1 | +26.5 | +14.7 to +38.2 |
| Short and long raw passages | 10 | 2 | +11.8 | +2.9 to +22.1 |

[Paired outcomes, family breakdowns, token receipts and source scope](raw-unscoped/raw-comparison.json)

A separate source-only budget stress test used the original hybrid scores. At 300 rendered tokens, the 190-token passage index returned all keyed evidence on 18 questions, the structural index on 17, and the long/short multiscale control on 7. The denominator is 34 questions with source coordinates. These extra budgets were examined after the 900-token exposure results.

Source coverage budget curve · Fine-grained passage controls

## Independent named-file questions

24 files and 48 questions. Each answer was independently graded for correctness and supporting citations. Questions with no official source coordinates still contribute to the native answer results.

| Reader | Luna supported | Sol supported | All keyed quotes visible | Source tokens, mean | Warm local lookup, median ms | Standalone vectors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Passage 190 | 28/48 | 44/48 | 25/32 | 834 | — | — |
| Passage 190 with two nearby fragments | 25/48 | 43/48 | 26/32 | 831 | — | — |
| Full structure | 32/48 | 42/48 | 24/32 | 861 | 1.89 | 1,717 |
| Passage 425 | 27/48 | 43/48 | 28/32 | 823 | 1.72 | 238 |
| Passage 425 with full neighbor | 27/48 | 42/48 | 27/32 | 823 | 1.69 | 238 |
| Short and long raw passages | 32/48 | 44/48 | 26/32 | 835 | 1.76 | 1,143 |

Paired fully supported answers, structural reader against each stronger passage control

| Comparator | Structure wins | Structure losses | Difference, percentage points | 95% cluster interval |
| --- | ---: | ---: | ---: | ---: |
| Passage 425 | 13 | 9 | +4.2 | -4.2 to +12.5 |
| Passage 425 with full neighbor | 15 | 10 | +5.2 | -5.2 to +15.6 |
| Short and long raw passages | 8 | 10 | -2.1 | -9.4 to +4.2 |

[Paired outcomes, family breakdowns, token receipts and source scope](raw-external-b-scoped/raw-comparison.json)

A separate source-only budget stress test used the original hybrid scores. At 300 rendered tokens, the 190-token passage index returned all keyed evidence on 19 questions, the structural index on 16, and the long/short multiscale control on 13. The denominator is 32 questions with source coordinates. These extra budgets were examined after the 900-token exposure results.

Source coverage budget curve · Fine-grained passage controls

An independent source-only review checked the sixteen public-service question keys. Excluding 7 invalid or underspecified items leaves 41 of 48 questions. The other 32 are retained. The main results above continue to include every question.

| Reader | Luna fully supported | Sol fully supported |
| --- | ---: | ---: |
| Passage 190 | 25/41 | 37/41 |
| Passage 190 with two nearby fragments | 22/41 | 37/41 |
| Passage 425 | 24/41 | 36/41 |
| Passage 425 with full neighbor | 24/41 | 36/41 |
| Short and long raw passages | 29/41 | 37/41 |
| Full structure | 27/41 | 36/41 |

Independent key sensitivity

## Independent index cost

On the independent 30-file library, two reversed-order runs rebuilt the exact index strings with a fresh local MiniLM embedding cache each time. All reconstructed embeddings agreed with the archived index vectors to cosine similarity above 0.99999. The build time covers FTS5 and dense indexing after the strings are prepared. The local byte count includes committed FTS5 pages and float32 vectors.

| Reader | Local FTS5 and vector MB | First cold build, s | Second cold build, s |
| --- | ---: | ---: | ---: |
| Passage 190 | 1.74 | 18.0 | 17.0 |
| Passage 425 | 1.20 | 17.7 | 20.0 |
| Short and long passages | 3.44 | 34.5 | 38.5 |
| Full structure | 4.68 | 56.6 | 106.7 |

Running both structural and multiscale lookup requires 8.11 MB of these local index components before source files, locator metadata, graph edges or ANN infrastructure. Measured local indexes and build receipts

## Reading the measures

The paired differences keep both model answers together for each question. For published B they also keep questions from the same source file together. Intervals resample within source family. The detailed results give a sensitivity estimate grouping questions by their referenced document sets in the unscoped libraries. Native runtime across receipt-reuse waves can reflect service load.

Vector counts are estimates for deploying each strategy alone. They exclude original text, lexical storage, metadata, and vector-index overhead. The warm search timing uses serial requests on a shared machine and checks that each lookup reproduces the frozen source packet. No Azure request-unit or production dollar costs were measured.
