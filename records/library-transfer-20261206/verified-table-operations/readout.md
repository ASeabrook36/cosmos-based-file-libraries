# Calculate on a verified source table

The local reader loaded 144 distinct original tables and their source HTML, TSV, CSV and page metadata. It answered the human question about its given table. At ingestion it mapped cells to row and column addresses. At query time a typed expression could count, sum, average, compare, or return a filtered value. Each complete calculation saved the source revision, predicate, every inspected row, matching rows, contributing cell addresses and values. A valid execution certificate verifies what the expression calculated. Separate scoring checked whether its answer matched the publisher’s denotation. Competing passage readers were given the identical expression and could calculate over all fully visible cells, including partial-table guesses.

## 160-token source allowance

| Question cohort and caller | Cases | Plans | Computed answers | Typed exact | Strongest passage exact | Passage method | Typed change, pp | 95% paired interval, pp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| both / automatic / all | 144 | 84 | 80 | 31 | 15 | compact/flat190 | 11.11 | [4.86, 16.67] |
| both / automatic / natural | 48 | 22 | 20 | 12 | 10 | compact/flat190 | 4.17 | [-6.25, 14.58] |
| both / automatic / quantity_wording | 96 | 62 | 60 | 19 | 6 | labels/flat190 | 13.54 | [5.21, 20.83] |
| both / automatic / numeric | 107 | 76 | 73 | 26 | 12 | compact/flat190 | 13.08 | [5.61, 20.56] |
| both / automatic / quantity_numeric | 79 | 60 | 58 | 19 | 6 | labels/flat190 | 16.46 | [6.33, 25.32] |
| A / automatic / quantity_numeric | 35 | 26 | 25 | 5 | 4 | labels/flat190 | 2.86 | [-11.43, 11.43] |
| B / automatic / quantity_numeric | 44 | 34 | 33 | 14 | 2 | compact/flat190 | 27.27 | [11.36, 38.64] |
| both / independent / all | 24 | 19 | 18 | 17 | 7 | compact/flat190 | 41.67 | [29.17, 54.17] |
| both / independent / natural | 8 | 4 | 4 | 4 | 4 | compact/flat190 | 0.0 | [0.0, 0.0] |
| both / independent / quantity_wording | 16 | 15 | 14 | 13 | 3 | compact/flat190 | 62.5 | [37.5, 75.0] |
| both / independent / numeric | 17 | 15 | 14 | 13 | 5 | compact/flat190 | 47.06 | [29.41, 64.71] |
| both / independent / quantity_numeric | 13 | 12 | 11 | 10 | 2 | compact/flat190 | 61.54 | [38.46, 76.92] |
| A / independent / quantity_numeric | 6 | 5 | 4 | 3 | 1 | compact/flat190 | 33.33 | [0.0, 66.67] |
| B / independent / quantity_numeric | 7 | 7 | 7 | 7 | 1 | compact/flat190 | 85.71 | [57.14, 100.0] |

| Reader, on quantity-wording numeric keys | Exact | Correct with complete input scope | Mean visible response tokens | Median warm lookup + compute ms |
| --- | --- | --- | --- | --- |
| typed | 19 | 19 | 62.6 | 0.12 |
| compact/flat190 | 5 | 1 | 158.7 | 1.96 |
| compact/near190 | 5 | 1 | 158.7 | 1.69 |
| compact/flat425 | 4 | 1 | 158.7 | 2.0 |
| compact/near425 | 4 | 1 | 158.7 | 1.67 |
| labels/flat190 | 6 | 0 | 159.6 | 2.0 |
| labels/near190 | 6 | 0 | 159.6 | 1.7 |
| labels/flat425 | 3 | 0 | 160 | 2.06 |
| labels/near425 | 3 | 0 | 160 | 1.68 |
| compact/whole | 1 | 1 | 8.9 | 0.07 |
| labels/whole | 0 | 0 | 0 | 0.07 |

The automatic caller’s expression cost an additional 11.9 tokens per selected case on average. The median source has 16 data rows. Service-side lexicon construction took a median 0.14 ms per table. Its executed receipts occupy a median 676.5 bytes before compression. Every input remains openable by its row and column address.

## 900-token source allowance

| Question cohort and caller | Cases | Plans | Computed answers | Typed exact | Strongest passage exact | Passage method | Typed change, pp | 95% paired interval, pp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| both / automatic / all | 144 | 84 | 80 | 31 | 29 | compact/flat190 | 1.39 | [0.0, 3.47] |
| both / automatic / natural | 48 | 22 | 20 | 12 | 12 | compact/flat190 | 0.0 | [0.0, 0.0] |
| both / automatic / quantity_wording | 96 | 62 | 60 | 19 | 17 | compact/flat190 | 2.08 | [0.0, 5.21] |
| both / automatic / numeric | 107 | 76 | 73 | 26 | 24 | compact/flat190 | 1.87 | [0.0, 4.67] |
| both / automatic / quantity_numeric | 79 | 60 | 58 | 19 | 17 | compact/flat190 | 2.53 | [0.0, 6.33] |
| A / automatic / quantity_numeric | 35 | 26 | 25 | 5 | 3 | compact/flat190 | 5.71 | [0.0, 14.29] |
| B / automatic / quantity_numeric | 44 | 34 | 33 | 14 | 14 | compact/flat190 | 0.0 | [0.0, 0.0] |
| both / independent / all | 24 | 19 | 18 | 17 | 15 | compact/flat190 | 8.33 | [0.0, 20.83] |
| both / independent / natural | 8 | 4 | 4 | 4 | 4 | compact/flat190 | 0.0 | [0.0, 0.0] |
| both / independent / quantity_wording | 16 | 15 | 14 | 13 | 11 | compact/flat190 | 12.5 | [0.0, 31.25] |
| both / independent / numeric | 17 | 15 | 14 | 13 | 11 | compact/flat190 | 11.76 | [0.0, 29.41] |
| both / independent / quantity_numeric | 13 | 12 | 11 | 10 | 8 | compact/flat190 | 15.38 | [0.0, 38.46] |
| A / independent / quantity_numeric | 6 | 5 | 4 | 3 | 2 | compact/flat190 | 16.67 | [0.0, 50.0] |
| B / independent / quantity_numeric | 7 | 7 | 7 | 7 | 6 | compact/flat190 | 14.29 | [0.0, 42.86] |

| Reader, on quantity-wording numeric keys | Exact | Correct with complete input scope | Mean visible response tokens | Median warm lookup + compute ms |
| --- | --- | --- | --- | --- |
| typed | 19 | 19 | 62.6 | 0.12 |
| compact/flat190 | 17 | 13 | 518.5 | 1.92 |
| compact/near190 | 17 | 13 | 518.6 | 1.82 |
| compact/flat425 | 17 | 14 | 504.5 | 1.78 |
| compact/near425 | 17 | 14 | 504.9 | 1.68 |
| labels/flat190 | 14 | 8 | 702.4 | 2.97 |
| labels/near190 | 14 | 8 | 702.4 | 1.95 |
| labels/flat425 | 15 | 8 | 688.0 | 2.63 |
| labels/near425 | 14 | 8 | 688.2 | 1.73 |
| compact/whole | 14 | 14 | 285.1 | 0.09 |
| labels/whole | 9 | 8 | 295.2 | 0.08 |

The automatic caller’s expression cost an additional 11.9 tokens per selected case on average. The median source has 16 data rows. Service-side lexicon construction took a median 0.14 ms per table. Its executed receipts occupy a median 676.5 bytes before compression. Every input remains openable by its row and column address.

The prespecified promotion rule did not pass. The strongest ordinary condition is selected over eight combinations of source display, chunk length and neighboring text, including re-selection on each bootstrap draw. Rows remain paired by original table and resampled within panel and question-selection stratum. A whole-table text read is a separate control. Its reported token mean includes zero for requests that exceed the cap. Timings cover the local search and deterministic executor. Full model context, answer quality, tool selection, and user latency require a live agent trial. The charge for full receipts is stored and service-side; the compact response is what a single caller would receive. The task starts with one known table. [Publisher’s benchmark](https://github.com/ppasupat/WikiTableQuestions)

The two independent callers correctly translated many more questions than the automatic caller. On their same 24 cases the automatic operation produced 6 correct answers and the independent expressions produced 17. The 12-case blind automatic-plan intent audit judged four expressions responsive, seven wrong for the question and one ambiguous. Independent caller labor and model-context cost were unmeasured; for that arm the local time table includes executor CPU and the common automatic planning-time allowance only. Product interpretation, examples and audit
