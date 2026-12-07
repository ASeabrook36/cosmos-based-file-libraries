# Ordinary BM25 passage coverage on KaggleDBQA

Every original question searched its correct named table. The ordinary controls ranked passages using only the natural wording. The verified selection tool was given the translated publisher program. Both read the same 497,098 original rows in 10 named SQLite tables. The output budget includes original row identifiers and field labels.

| Cohort | Evidence budget | Passage method | All values present anywhere | All result rows witnessed | Full source or declared-unique proof | Mean visible tokens |
|---|---:|---|---:|---:|---:|---:|
| all21 | 700 | flat | 3 | 3 | 0 | 672 |
| all21 | 700 | near | 4 | 3 | 0 | 675 |
| all21 | 1,900 | flat | 5 | 5 | 3 | 1811 |
| all21 | 1,900 | near | 5 | 5 | 3 | 1812 |
| all21 | 5,000 | flat | 6 | 6 | 3 | 4462 |
| all21 | 5,000 | near | 6 | 6 | 3 | 4462 |
| returned15 | 700 | flat | 3 | 3 | 0 | 670 |
| returned15 | 700 | near | 4 | 3 | 0 | 673 |
| returned15 | 1,900 | flat | 5 | 5 | 3 | 1785 |
| returned15 | 1,900 | near | 5 | 5 | 3 | 1787 |
| returned15 | 5,000 | flat | 6 | 6 | 3 | 4258 |
| returned15 | 5,000 | near | 6 | 6 | 3 | 4255 |
| largePositive12 | 700 | flat | 1 | 1 | 0 | 668 |
| largePositive12 | 700 | near | 2 | 1 | 0 | 672 |
| largePositive12 | 1,900 | flat | 2 | 2 | 0 | 1880 |
| largePositive12 | 1,900 | near | 2 | 2 | 0 | 1882 |
| largePositive12 | 5,000 | flat | 3 | 3 | 0 | 4972 |
| largePositive12 | 5,000 | near | 3 | 3 | 0 | 4968 |
| refused6 | 700 | flat | 0 | 0 | 0 | 676 |
| refused6 | 700 | near | 0 | 0 | 0 | 680 |
| refused6 | 1,900 | flat | 0 | 0 | 0 | 1876 |
| refused6 | 1,900 | near | 0 | 0 | 0 | 1875 |
| refused6 | 5,000 | flat | 0 | 0 | 0 | 4972 |
| refused6 | 5,000 | near | 0 | 0 | 0 | 4979 |

The three evidence columns answer different questions. A value mentioned in another column can satisfy the first. The second requires all projected tuples, with duplicate counts, on original rows that genuinely match the source query and its extremum or sort where relevant. A distinct value may be witnessed by any qualifying original row. This test gives passages credit regardless of their display order. The last column credits the entire source or a positive equality lookup on an explicitly unique source key. It is a conservative source-completeness test. A model could reasonably answer a simple lookup after reading one clear row.

The operation returned complete and independently verified answers for 15 of 21; all 15 were nonempty. Twelve of these fifteen came from tables that exceeded 5,000 tokens. The remaining six plans exceeded the operation’s 32-row cap. Their rows remain in the all-question comparison. The results measure evidence access with a supplied table and an oracle operation plan. No agent selected an operation or answered a question in this experiment.

[Counts and original receipt hashes](bm25-results.json) · Original 21-case selection · [Verified operation coverage](../verified-results.json)
