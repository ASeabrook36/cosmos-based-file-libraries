# Give the ordinary reader the whole table whenever it fits

On the same 32 original WikiTableQuestions tables, the router counted the exact tokens of the complete rendered table, original citation and preview. When all fit it reused the byte-identical original model prompt, answer and support grade. Oversize sources used the previously graded ranked passage and neighbor. A separate exploratory route sent oversize cases to the original 900-token all-row calculator. Its 160-token entry point can therefore spend 900 tokens.

| Initial cap | Method | Whole / 32 | Supported Luna / 32 | Supported Sol / 32 | Total / 64 | Mean source / provider input / output | Median seconds | Mean final + planning turns |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 160 | ordinary | 0 | 3 | 7 | 10 | 160 / 12659 / 104 | 6.75 | 1.00 |
| 160 | wholeOtherwiseOrdinary | 0 | 3 | 7 | 10 | 160 / 12659 / 104 | 6.75 | 1.00 |
| 160 | wholeOtherwiseCalc900 | 0 | 15 | 27 | 42 | 594 / 26155 / 214 | 14.99 | 2.00 |
| 900 | ordinary | 0 | 12 | 22 | 34 | 578 / 13071 / 121 | 7.15 | 1.00 |
| 900 | wholeOtherwiseOrdinary | 25 | 15 | 24 | 39 | 560 / 13058 / 95 | 6.63 | 1.00 |
| 900 | wholeOtherwiseCalc900 | 25 | 16 | 28 | 44 | 560 / 16062 / 115 | 7.83 | 1.22 |

At 900 tokens the size-only ordinary route gained 6 and lost 1 paired model/question outcomes, a +7.8 percentage point change. The 95% table-clustered bootstrap interval was +0.0 to +17.2. The two tiers share the same 32 source questions.

All costs use the chosen original answer attempts and local source rendering. The calculator includes its planning turn. Times combine historical runs, and a deployed router would additionally need the local source-size check. Storing that token count by source revision and renderer version would avoid retokenizing a table on every request. The rule was devised after the original answers were graded, and has not been independently tested on another library.

Exact answer receipts and route accounting · [Original matched comparison](ordinary-vs-calculated-tables.md)
