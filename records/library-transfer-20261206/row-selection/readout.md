# What a bounded row-selection tool can answer

The tool accepts column names through their original indices, filters, order and an optional limit. It returns complete typed results from the named SQLite table with a source receipt. This experiment supplied the correct table and translated the publisher's program. A model still needs to find the table and choose a plan from the user's words.

| Fresh, unique question/program pairs | Row plans in scope | Complete results agreeing with SQL | Nonempty / empty | Scalar result alone | Either tool | Mean response tokens |
|---|---:|---:|---:|---:|---:|---:|
| Spider (1101) | 262 | 254 | 250 / 4 | 59 | 313 | 211 |
| KaggleDBQA (76) | 21 | 15 | 15 / 0 | 0 | 15 | 190 |

Each returned selection fit 32 rows and 700 tokens including its available receipt. All 269 agreed with the original, unmodified SQL and reopened against the original database in a separate connection. Four Spider results established that no rows matched. Five Spider results cut an ordering tie or used an unspecified order at a limit; a consistent tie break can select a different valid result in another execution.

| Source | Full source-table budget | Questions where the complete, sole referenced table fits | Exact selections on tables too large to show | Of those, nonempty |
|---|---:|---:|---:|---:|
| Spider | 900 | 580 | 4 | 4 |
| Spider | 1900 | 592 | 0 | 0 |
| Spider | 5000 | 597 | 0 | 0 |
| KaggleDBQA | 900 | 5 | 12 | 12 |
| KaggleDBQA | 1900 | 5 | 12 | 12 |
| KaggleDBQA | 5000 | 5 | 12 | 12 |

All twelve KaggleDBQA selections on tables larger than 5,000 tokens returned positive evidence. Every successful Spider table fit at 1,900 tokens. A smaller ordinary excerpt can still suffice, so these counts measure source access; they do not establish an advantage in practical answer accuracy, speed or tokens.

The original releases contain 2,233 upstream questions across these sources. The frozen ledger removes previous questions and programs and duplicate wordings or publisher programs, retaining 1,177 questions from 44 databases. Thirty-nine of forty Spider databases and two of four KaggleDBQA databases appeared in earlier scored trials. The 76 fresh KaggleDBQA questions exclude the six previously studied scalar examples, which contributes to the absence of scalar plans on this panel.

The preregistered 12-question planning reserve per release was selected before execution, independent of whether the answer would fit. Actual coverage was 11/12 Spider and 9/12 KaggleDBQA. Model planning remains untested.

Review of six original questions per release found four faithful and two ambiguous Spider programs, and one faithful, three ambiguous and two conflicting KaggleDBQA programs. Examples include a district revenue to statewide math-score ratio described as a school-level ratio, and a “2000s” query that includes 2010. Four independent checks read raw typed values from the original SQLite files and reproduced the benchmark results without using the reference SQL.

An initial evaluator overlooked five case variants of original SQLite table names. The correction replays only the affected scalar and whole-table comparisons. All original receipts and returned projection results remain available. Database-sized and table-sized coverage uses the full original column values and headers, before model judgment. A confirmed empty set is a result of executing a predicate on the entire source; identifying a matching header alone cannot establish it.

[Verified counts and four original checks](verified-results.json) · Original source and exclusion ledger · Frozen planning and validity samples · [Initial source results](results.json) · Independent Spider wording review · KaggleDBQA wording review
