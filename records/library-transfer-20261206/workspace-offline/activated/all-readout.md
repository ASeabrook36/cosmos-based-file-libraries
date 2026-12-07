# Historical local-judge results

A subsequent inspection of all 42 answers and original workbooks found the judge could credit a number present only in the cited evidence. The checked result is **3/14 fully grounded structured answers, 0/14 nearby and 0/14 flat**. Five structured answers stated the relevant original number. The tables below preserve the initial local judge decisions for comparison. [Answer-by-answer original-source audit](original-answer-audit.md)

The two Qwen2.5 readers answered the same sampled questions with up to 1,900 source tokens per condition. Each exact question and set of printed sources was answered once per reader. The structured arm reused the ordinary answer whenever its actual evidence was identical. A separate blind Qwen2.5 7B pass read the proposed answer and only its cited excerpts. This same-family judge provides a model assessment.

7 questions were sampled. The verified operation appeared on 7. Source-grounded grades used 39 distinct masked answer cards.

| Group | Reader | Supported / attempted | Original evidence full | Reference equivalent | Confident error¹ | Withheld | Input + output tokens² | Seconds² |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| all | flat190 | 0/14 | 0 | 0 | 4 | 1 | 2388 + 62 | 7.59 |
| all | near190 | 1/14 | 1 | 1 | 2 | 4 | 2443 + 73 | 7.90 |
| all | agent | 6/14 | 6 | 5 | 1 | 1 | 2374 + 58 | 7.46 |
| activated | flat190 | 0/14 | 0 | 0 | 4 | 1 | 2388 + 62 | 7.59 |
| activated | near190 | 1/14 | 1 | 1 | 2 | 4 | 2443 + 73 | 7.90 |
| activated | agent | 6/14 | 6 | 5 | 1 | 1 | 2374 + 58 | 7.46 |
| small | flat190 | 0/7 | 0 | 0 | 1 | 1 | 2388 + 90 | 3.59 |
| small | near190 | 1/7 | 1 | 0 | 1 | 2 | 2443 + 112 | 3.88 |
| small | agent | 2/7 | 2 | 1 | 0 | 1 | 2374 + 83 | 3.50 |
| large | flat190 | 0/7 | 0 | 0 | 3 | 0 | 2388 + 34 | 11.60 |
| large | near190 | 0/7 | 0 | 1 | 1 | 2 | 2443 + 35 | 11.91 |
| large | agent | 4/7 | 4 | 4 | 1 | 0 | 2374 + 33 | 11.42 |
| product_manager | flat190 | 0/12 | 0 | 0 | 4 | 1 | 2433 + 67 | 7.80 |
| product_manager | near190 | 1/12 | 1 | 1 | 2 | 2 | 2475 + 64 | 7.73 |
| product_manager | agent | 5/12 | 5 | 5 | 1 | 1 | 2412 + 62 | 7.69 |
| backend_developer | flat190 | 0/2 | 0 | 0 | 0 | 0 | 2120 + 35 | 6.35 |
| backend_developer | near190 | 0/2 | 0 | 0 | 0 | 2 | 2249 + 132 | 8.89 |
| backend_developer | agent | 1/2 | 1 | 0 | 0 | 0 | 2145 + 30 | 6.10 |

Fully supported requires a complete asserted answer, full support from its actually cited excerpts, valid source handles and coverage of every required, verifiably mapped original file. Original evidence full omits the benchmark-file and asserted-status tests. ¹ Includes asserted material errors in qualified answers. ² Arithmetic mean per answer, including prompt preparation inside llama.cpp and decoding. The recorded time excludes indexing and retrieval. Timings reflect this machine under concurrent workload. Complete results include the median, p95, source-token counts and 10,000 paired source-scenario bootstrap resamples.

Per-question grades, scopes and costs · [Paired end-to-end metrics](all-results.json)

These seven questions cover three source scenarios. They are all the cases on which the rule activated in the two previously studied libraries, selected after observing its 7/208 activation rate. Six model–question pairs gained full support and one lost it against nearby passages. The result estimates performance on this small group of known activations. It cannot estimate a general effect across library questions. Including the observed search yields 7.61 seconds for flat passages, 7.92 for nearby passages and 7.48 for the source operation per answer, averaged across both tiers. [Matched original search and answer timings](all-latency.json)
