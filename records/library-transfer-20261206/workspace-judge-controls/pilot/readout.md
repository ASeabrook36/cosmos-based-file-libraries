# How much confidence to place in the answer scores

The original 7B judge received the proposed answer and only its cited evidence. In a separate check, the question, reference and cited excerpts stayed the same while the proposed answer was replaced. Each replacement below withholds the requested answer. A full-support grade is an error in that check.

| Replacement | Fully supported grades | Completed grades | Cases |
|---|---:|---:|---:|
| The single word “sufficient” | 1 | 8 | 8 |
| An explicit abstention | 1 | 8 | 8 |

The two replacements use the same sampled cards. These counts test susceptibility to evidence leaking into the grade. They do not estimate the fraction of all trial answers judged incorrectly.

| Comparison | Actual answers | Exact nonanswers | Nonanswers credited as fully supported |
|---|---:|---:|---:|
| static | 72 | 30 | 0 |
| interactive | 48 | 21 | 0 |

## Answering an exact quotation question

For explicit single-blank questions naming a file, a mechanical check requires the answer to state the missing value or the completed statement, plus the completed quotation in a valid citation to that file. Other defensible phrasings may fall outside this check.

| Treatment | Eligible answers | Judge credited | Exact answer and source confirmed |
|---|---:|---:|---:|
| static/flat190 | 4 | 3 | 3 |
| static/near190 | 4 | 2 | 1 |
| static/agent | 4 | 3 | 3 |
| interactive/read | 4 | 3 | 2 |
| interactive/source | 4 | 2 | 2 |

Every negative control · [All quotation checks](../../workspace-quote-answers/pilot/results.json)
