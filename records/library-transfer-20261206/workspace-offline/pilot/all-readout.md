# Offline workspace answer comparison

The two Qwen2.5 readers answered the same sampled questions with up to 1,900 source tokens per condition. Each exact question and set of printed sources was answered once per reader. The structured arm reused the ordinary answer whenever its actual evidence was identical. A separate blind Qwen2.5 7B pass read the proposed answer and only its cited excerpts. This same-family judge provides a model assessment.

12 questions were sampled. The verified operation appeared on 0. Source-grounded grades used 35 distinct masked answer cards.

| Group | Reader | Supported / attempted | Original evidence full | Reference equivalent | Confident error¹ | Withheld | Input + output tokens² | Seconds² |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | flat190 | 4/24 | 6 | 6 | 0 | 15 | 2161 + 123 | 9.69 |
| all | near190 | 5/24 | 7 | 7 | 0 | 15 | 2146 + 132 | 10.78 |
| all | agent | 4/24 | 6 | 6 | 0 | 15 | 2161 + 123 | 9.69 |
| fallback | flat190 | 4/24 | 6 | 6 | 0 | 15 | 2161 + 123 | 9.69 |
| fallback | near190 | 5/24 | 7 | 7 | 0 | 15 | 2146 + 132 | 10.78 |
| fallback | agent | 4/24 | 6 | 6 | 0 | 15 | 2161 + 123 | 9.69 |
| small | flat190 | 2/12 | 3 | 3 | 0 | 9 | 2161 + 176 | 5.29 |
| small | near190 | 1/12 | 3 | 3 | 0 | 9 | 2146 + 168 | 5.15 |
| small | agent | 2/12 | 3 | 3 | 0 | 9 | 2161 + 176 | 5.29 |
| large | flat190 | 2/12 | 3 | 3 | 0 | 6 | 2161 + 69 | 14.10 |
| large | near190 | 4/12 | 4 | 4 | 0 | 6 | 2146 + 96 | 16.41 |
| large | agent | 2/12 | 3 | 3 | 0 | 6 | 2161 + 69 | 14.10 |
| product_manager | flat190 | 0/12 | 1 | 1 | 0 | 10 | 2204 + 137 | 9.47 |
| product_manager | near190 | 0/12 | 0 | 0 | 0 | 9 | 2172 + 167 | 12.62 |
| product_manager | agent | 0/12 | 1 | 1 | 0 | 10 | 2204 + 137 | 9.47 |
| backend_developer | flat190 | 4/12 | 5 | 5 | 0 | 5 | 2118 + 108 | 9.91 |
| backend_developer | near190 | 5/12 | 7 | 7 | 0 | 6 | 2119 + 97 | 8.94 |
| backend_developer | agent | 4/12 | 5 | 5 | 0 | 5 | 2118 + 108 | 9.91 |

Fully supported requires a complete asserted answer, full support from its actually cited excerpts, valid source handles and coverage of every required, verifiably mapped original file. Original evidence full omits the benchmark-file and asserted-status tests. ¹ Includes asserted material errors in qualified answers. ² Arithmetic mean per answer, including prompt preparation inside llama.cpp and decoding. The recorded time excludes indexing and retrieval. Timings reflect this machine under concurrent workload. Complete results include the median, p95, source-token counts and 10,000 paired source-scenario bootstrap resamples.

Per-question grades, scopes and costs · [Paired end-to-end metrics](all-results.json)

Across eight independently sampled, distinct questions an audit agreed with the local judge on whether the cited passages established the full answer on all eight (two full and six non-full). The exact four-way support classification agreed on four of eight, as did the three-way publisher-reference classification. The pilot provides little precision for those finer distinctions. Including each actual retrieval adds about 0.05 seconds per answer to the pooled means, giving 9.74 seconds for ordinary passage and guarded fallback, and 10.84 seconds for nearby passages. [Independent calibration](evaluator/calibration/agreement.json) · [Observed retrieval and answer timing](all-latency.json)
