# Offline workspace answer comparison

The two Qwen2.5 readers answered the same sampled questions with up to 1,900 source tokens per condition. Each exact question and set of printed sources was answered once per reader. The structured arm reused the ordinary answer whenever its actual evidence was identical. A separate blind Qwen2.5 7B pass read the proposed answer and only its cited excerpts. This same-family judge provides a model assessment.

90 questions were sampled. The verified operation appeared on 3. Source-grounded grades used 297 distinct masked answer cards.

| Group | Reader | Supported / attempted | Original evidence full | Reference equivalent | Confident error¹ | Withheld | Input + output tokens² | Seconds² |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | flat190 | 24/180 | 33 | 32 | 6 | 111 | 2166 + 114 | 8.92 |
| all | near190 | 25/180 | 39 | 35 | 4 | 112 | 2172 + 117 | 9.15 |
| all | agent | 25/180 | 34 | 33 | 5 | 110 | 2168 + 113 | 8.89 |
| activated | flat190 | 3/6 | 3 | 3 | 1 | 1 | 1885 + 78 | 6.95 |
| activated | near190 | 3/6 | 3 | 3 | 1 | 1 | 1893 + 84 | 6.97 |
| activated | agent | 4/6 | 4 | 4 | 0 | 0 | 1929 + 41 | 6.25 |
| fallback | flat190 | 21/174 | 30 | 29 | 5 | 110 | 2176 + 116 | 8.98 |
| fallback | near190 | 22/174 | 36 | 32 | 3 | 111 | 2182 + 118 | 9.22 |
| fallback | agent | 21/174 | 30 | 29 | 5 | 110 | 2176 + 116 | 8.98 |
| small | flat190 | 7/90 | 12 | 10 | 5 | 54 | 2166 + 160 | 5.19 |
| small | near190 | 10/90 | 18 | 17 | 3 | 54 | 2172 + 158 | 5.19 |
| small | agent | 7/90 | 12 | 10 | 5 | 53 | 2168 + 158 | 5.14 |
| large | flat190 | 17/90 | 21 | 22 | 1 | 57 | 2166 + 69 | 12.64 |
| large | near190 | 15/90 | 21 | 18 | 1 | 58 | 2172 + 76 | 13.10 |
| large | agent | 18/90 | 22 | 23 | 0 | 57 | 2168 + 69 | 12.64 |
| logistics_manager | flat190 | 12/60 | 15 | 14 | 3 | 34 | 2349 + 119 | 9.52 |
| logistics_manager | near190 | 15/60 | 20 | 18 | 0 | 36 | 2341 + 127 | 9.89 |
| logistics_manager | agent | 12/60 | 15 | 14 | 3 | 34 | 2349 + 119 | 9.52 |
| operations_manager | flat190 | 3/60 | 8 | 7 | 2 | 43 | 2074 + 123 | 9.07 |
| operations_manager | near190 | 3/60 | 9 | 8 | 1 | 38 | 2098 + 117 | 9.02 |
| operations_manager | agent | 4/60 | 9 | 8 | 1 | 42 | 2077 + 119 | 8.99 |
| researcher | flat190 | 9/60 | 10 | 11 | 1 | 34 | 2076 + 102 | 8.16 |
| researcher | near190 | 7/60 | 10 | 9 | 3 | 38 | 2076 + 107 | 8.53 |
| researcher | agent | 9/60 | 10 | 11 | 1 | 34 | 2078 + 102 | 8.17 |

Fully supported requires a complete asserted answer, full support from its actually cited excerpts, valid source handles and coverage of every required, verifiably mapped original file. Original evidence full omits the benchmark-file and asserted-status tests. ¹ Includes asserted material errors in qualified answers. ² Arithmetic mean per answer, including prompt preparation inside llama.cpp and decoding. The recorded time excludes indexing and retrieval. Timings reflect this machine under concurrent workload. Complete results include the median, p95, source-token counts and 10,000 paired source-scenario bootstrap resamples.

Per-question grades, scopes and costs · [Paired end-to-end metrics](all-results.json)
