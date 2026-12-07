# Measured local storage and retrieval time

The on-disk artifacts are actual SQLite FTS5 databases, normalized float32 local embedding arrays and JSON-lines source text with character offsets. The source text and offsets are included in the total. The original file bytes and any Azure index or service costs are separate.

| Panel | Target | Chunks | FTS bytes | Vector bytes | Serving text/map bytes | Total bytes | Allocated bytes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| u1 | 500 | 824 | 2416640 | 1265792 | 1925431 | 5607863 | 6410240 |
| u1 | 425 | 916 | 2228224 | 1407104 | 1972992 | 5608320 | 5611520 |
| u2 | 500 | 826 | 2596864 | 1268864 | 2099016 | 5964744 | 5967872 |
| u2 | 425 | 943 | 2412544 | 1448576 | 2157250 | 6018370 | 6021120 |
| scope-b | 500 | 267 | 1470464 | 413184 | 621541 | 2505189 | 2617344 |
| scope-b | 425 | 303 | 1404928 | 468480 | 638606 | 2512014 | 2621440 |
| scope-c | 500 | 302 | 1613824 | 466944 | 731169 | 2811937 | 2904064 |
| scope-c | 425 | 338 | 1564672 | 522240 | 747026 | 2833938 | 2916352 |
| primary | 500 | 240 | 479232 | 368768 | 389953 | 1237953 | 1245184 |
| primary | 425 | 255 | 446464 | 391808 | 397084 | 1235356 | 1236992 |
| unscoped | 500 | 288 | 868352 | 442496 | 695889 | 2006737 | 2011136 |
| unscoped | 425 | 322 | 843776 | 494720 | 711709 | 2050205 | 2052096 |

## Timings

Three fresh interpreter and encoder processes each fetched one preselected question per setting and library. The complete fresh-process number includes Python startup, loading benchmark inputs and verifying the outputs. Cold query time begins before loading that query’s persisted index. Warm times cover real uncached query embeddings, ranking and 900-token packing for two complete additional passes. Every returned original source receipt and packet was identical to the frozen study. Shared host load and OS filesystem caches are uncontrolled.

| Panel | Target | Cold query ms | Cold process ms | Warm query ms | Warm p95 ms | Warm rank/pack ms | Warm query embedding ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| u1 | 500 | 348.18 | 1288.31 | 14.12 | 45.31 | 2.73 | 10.59 |
| u1 | 425 | 434.69 | 1490.24 | 12.09 | 70.48 | 2.92 | 8.36 |
| u2 | 500 | 317.41 | 1044.25 | 10.49 | 26.75 | 3.3 | 7.25 |
| u2 | 425 | 293.0 | 1389.4 | 13.34 | 64.9 | 3.29 | 9.51 |
| scope-b | 500 | 380.05 | 1165.95 | 7.52 | 19.94 | 0.52 | 6.7 |
| scope-b | 425 | 341.04 | 1283.71 | 8.28 | 42.52 | 0.5 | 7.51 |
| scope-c | 500 | 326.47 | 1119.03 | 7.61 | 17.49 | 0.59 | 7.06 |
| scope-c | 425 | 359.76 | 1147.93 | 7.09 | 26.93 | 0.54 | 6.37 |
| primary | 500 | 293.12 | 1052.44 | 9.43 | 28.29 | 1.34 | 7.96 |
| primary | 425 | 309.95 | 1181.11 | 10.22 | 17.39 | 1.45 | 8.95 |
| unscoped | 500 | 509.44 | 1503.87 | 10.14 | 24.32 | 1.48 | 8.26 |
| unscoped | 425 | 348.21 | 1114.61 | 10.42 | 31.27 | 1.43 | 8.83 |
