# Can an application show the verified value without another model turn?

This exploratory replay applies to an application that can display a short computed result and its citation as the final response. For a complete result with a resolvable handle within the source cap, it displays the exact expression and returned value. For an unsupported operation or a caller that elected to read, it uses the actual two-turn ordinary-fill answer already obtained. It retains complete calculations of the wrong quantity as errors. The model never rephrased a terminal result in this replay. Published-value agreement is the measured endpoint. The original blind final-answer-support endpoint applies to the separate interactive trial.

| Sources | Cap | Action policy | Exact | Terminal results | Mean source | Mean calls | Mean host input / cached / output | Median seconds | Change vs ordinary, pp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all32 | 160 | ordinary | 11/64 | 0 | 159.66 | 1 | 12659.41 / 7736 / 104.19 | 6.75 | 0.0 |
| all32 | 160 | full | 26/64 | 0 | 159.8 | 2 | 25727.42 / 11686 / 189.5 | 14.5 | 23.44 |
| all32 | 160 | direct | 30/64 | 30 | 141.09 | 1.53 | 19747.27 / 8544 / 149.06 | 12.41 | 29.69 |
| all32 | 900 | ordinary | 38/64 | 0 | 577.94 | 1 | 13071.16 / 7910 / 121 | 7.15 | 0.0 |
| all32 | 900 | full | 44/64 | 0 | 594.03 | 2 | 26154.97 / 11558 / 214.42 | 14.99 | 9.38 |
| all32 | 900 | direct | 43/64 | 30 | 373.78 | 1.53 | 19977.16 / 7640 / 166.61 | 12.95 | 7.81 |
| heldout28 | 160 | ordinary | 10/56 | 0 | 159.61 | 1 | 12659.36 / 8365.71 / 106.04 | 6.75 | 0.0 |
| heldout28 | 160 | selective | 19/56 | 0 | 159.73 | 1.79 | 22995.7 / 12432 / 172.05 | 13.2 | 16.07 |
| heldout28 | 160 | selectiveDirect | 23/56 | 23 | 143.88 | 1.38 | 17794.25 / 9316.57 / 133.96 | 10.49 | 23.21 |
| heldout28 | 900 | ordinary | 32/56 | 0 | 616.93 | 1 | 13109.71 / 8502.86 / 120.02 | 7.06 | 0.0 |
| heldout28 | 900 | selective | 34/56 | 0 | 616.71 | 1.14 | 15162.46 / 9760 / 130.2 | 7.34 | 3.57 |
| heldout28 | 900 | selectiveDirect | 34/56 | 3 | 574.45 | 1.09 | 14427.7 / 9321.14 / 126.18 | 7.07 | 3.57 |

The source charge on a terminal case includes the original preview and the native-generated operation's bounded service result. Prompt, schema, actual plan arguments and model usage remain charged to the original native caller. Opening an entire citation ledger is available on demand. An assistant host that always requires another generated final message cannot realize that saved call through this mechanism. Daily deployment costs, ambiguous real-world intentions and explanatory answers remain open.

[All original model-tier counts and paired source intervals](results.json) · Primary native answer results · [Original typed service](../../../../demo/library_transfer/native_table_ops/service.py)
