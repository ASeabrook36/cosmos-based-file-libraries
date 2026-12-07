# How much confidence to place in the answer scores

The original 7B judge received the proposed answer and only its cited evidence. In a separate check, the question, reference and cited excerpts stayed the same while the proposed answer was replaced. Each replacement below withholds the requested answer. A full-support grade is an error in that check.

| Replacement | Fully supported grades | Completed grades | Cases |
|---|---:|---:|---:|
| The single word “sufficient” | 0 | 8 | 8 |
| An explicit abstention | 0 | 8 | 8 |

The two replacements use the same sampled cards. These counts test susceptibility to evidence leaking into the grade. They do not estimate the fraction of all trial answers judged incorrectly.

| Comparison | Actual answers | Exact nonanswers | Nonanswers credited as fully supported |
|---|---:|---:|---:|
| static | 540 | 177 | 0 |
| interactive | 180 | 59 | 0 |

## Answering an exact quotation question

For explicit single-blank questions naming a file, a mechanical check requires the answer to state the missing value or the completed statement, plus the completed quotation in a valid citation to that file. Other defensible phrasings may fall outside this check.

| Treatment | Eligible answers | Judge credited | Exact answer and source confirmed |
|---|---:|---:|---:|
| static/flat190 | 14 | 6 | 3 |
| static/near190 | 14 | 10 | 6 |
| static/agent | 14 | 6 | 3 |
| interactive/read | 10 | 5 | 3 |
| interactive/source | 10 | 4 | 2 |

## Stating a computed number

For each sampled question with a reproducible scalar operation, the audit compared all three answers with the value obtained independently from the original file. It ignores numbers occurring only in recognisable paths or source identifiers. A numerical match still requires the right scope, meaning and citations.

| Returned evidence | Eligible | Asserted with a sole matching number | Multiple numbers including the value | Value absent | Judge credited while value absent |
|---|---:|---:|---:|---:|---:|
| flat190 | 0 | 0 | 0 | 0 | 0 |
| near190 | 0 | 0 | 0 | 0 | 0 |
| agent | 0 | 0 | 0 | 0 | 0 |

[Candidate values and original-source receipts](../workspace-offline/strict/evaluator/numeric-candidates/results.json)

Every negative control · [All quotation checks](../workspace-quote-answers/strict/results.json)
