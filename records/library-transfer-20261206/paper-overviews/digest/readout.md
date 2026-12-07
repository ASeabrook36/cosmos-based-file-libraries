# Source-only section digest comparison

Seven same-budget lexical readers searched 85 previously unused papers. The primary score requires all officially highlighted words in their original locations. This study measures source exposure.

| Sample | Reader | All | Complete highlights | Entire paragraphs | Located paragraphs | Exact extractive targets | Mean packet tokens | Median local query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | bm25Flat | 85 | 30/70 | 27/71 | 36/71 | 31/57 | 885.6 | 3.24 |
| All | bm25Near | 85 | 23/70 | 23/71 | 24/71 | 24/57 | 886.2 | 4.77 |
| All | bm25Diversify | 85 | 24/70 | 23/71 | 28/71 | 26/57 | 886.2 | 1.46 |
| All | headings | 85 | 15/70 | 14/71 | 19/71 | 14/57 | 886.7 | 3.01 |
| All | leadSummary | 85 | 16/70 | 15/71 | 22/71 | 16/57 | 887.4 | 2.32 |
| All | centralSummary | 85 | 18/70 | 17/71 | 23/71 | 17/57 | 888.4 | 2.14 |
| All | centralSummaryProtected | 85 | 22/70 | 21/71 | 28/71 | 21/57 | 888.5 | 1.63 |
| train | bm25Flat | 49 | 13/38 | 13/39 | 16/39 | 13/30 | 886.7 | 3.51 |
| train | bm25Near | 49 | 13/38 | 13/39 | 14/39 | 14/30 | 885.3 | 3.73 |
| train | bm25Diversify | 49 | 8/38 | 8/39 | 11/39 | 9/30 | 887.0 | 1.57 |
| train | headings | 49 | 5/38 | 5/39 | 8/39 | 5/30 | 886.7 | 2.84 |
| train | leadSummary | 49 | 6/38 | 6/39 | 9/39 | 6/30 | 886.5 | 2.19 |
| train | centralSummary | 49 | 8/38 | 8/39 | 12/39 | 8/30 | 889.3 | 2.1 |
| train | centralSummaryProtected | 49 | 9/38 | 9/39 | 14/39 | 9/30 | 889.4 | 1.67 |
| dev | bm25Flat | 36 | 17/32 | 14/32 | 20/32 | 18/27 | 884.2 | 3.08 |
| dev | bm25Near | 36 | 10/32 | 10/32 | 10/32 | 10/27 | 887.4 | 8.31 |
| dev | bm25Diversify | 36 | 16/32 | 15/32 | 17/32 | 17/27 | 885.0 | 1.31 |
| dev | headings | 36 | 10/32 | 9/32 | 11/32 | 9/27 | 886.9 | 3.02 |
| dev | leadSummary | 36 | 10/32 | 9/32 | 13/32 | 10/27 | 888.5 | 2.51 |
| dev | centralSummary | 36 | 10/32 | 9/32 | 11/32 | 9/27 | 887.2 | 2.23 |
| dev | centralSummaryProtected | 36 | 13/32 | 12/32 | 14/32 | 12/27 | 887.2 | 1.26 |
| Synthesis | bm25Flat | 25 | 9/22 | 9/22 | 10/22 | 9/17 | 886.8 | 2.61 |
| Synthesis | bm25Near | 25 | 9/22 | 9/22 | 9/22 | 8/17 | 885 | 4.71 |
| Synthesis | bm25Diversify | 25 | 7/22 | 7/22 | 7/22 | 8/17 | 886.3 | 1.5 |
| Synthesis | headings | 25 | 4/22 | 4/22 | 6/22 | 5/17 | 885.9 | 2.66 |
| Synthesis | leadSummary | 25 | 4/22 | 4/22 | 6/22 | 5/17 | 886.7 | 2.08 |
| Synthesis | centralSummary | 25 | 6/22 | 6/22 | 8/22 | 7/17 | 890.6 | 1.92 |
| Synthesis | centralSummaryProtected | 25 | 6/22 | 6/22 | 8/22 | 7/17 | 890.3 | 1.19 |
| List | bm25Flat | 60 | 21/48 | 18/49 | 26/49 | 22/40 | 885.1 | 3.67 |
| List | bm25Near | 60 | 14/48 | 14/49 | 15/49 | 16/40 | 886.7 | 5.02 |
| List | bm25Diversify | 60 | 17/48 | 16/49 | 21/49 | 18/40 | 886.1 | 1.39 |
| List | headings | 60 | 11/48 | 10/49 | 13/49 | 9/40 | 887.1 | 4.68 |
| List | leadSummary | 60 | 12/48 | 11/49 | 16/49 | 11/40 | 887.6 | 2.33 |
| List | centralSummary | 60 | 12/48 | 11/49 | 15/49 | 10/40 | 887.5 | 2.25 |
| List | centralSummaryProtected | 60 | 16/48 | 15/49 | 20/49 | 14/40 | 887.7 | 1.72 |

## Paired effects

| Grouping | Reader | Control | Scorable | Wins | Losses | Delta pp | 95% |
| --- | --- | --- | --- | --- | --- | --- | --- |
| All | headings | bm25Flat | 70 | 2 | 17 | -21.4 | [-32.9, -10.0] |
| All | headings | bm25Near | 70 | 6 | 14 | -11.4 | [-24.3, 1.4] |
| All | headings | bm25Diversify | 70 | 1 | 10 | -12.9 | [-21.4, -4.3] |
| All | leadSummary | bm25Flat | 70 | 2 | 16 | -20.0 | [-31.4, -10.0] |
| All | leadSummary | bm25Near | 70 | 7 | 14 | -10.0 | [-22.9, 2.9] |
| All | leadSummary | bm25Diversify | 70 | 2 | 10 | -11.4 | [-21.4, -2.9] |
| All | centralSummary | bm25Flat | 70 | 2 | 14 | -17.1 | [-27.1, -7.1] |
| All | centralSummary | bm25Near | 70 | 7 | 12 | -7.1 | [-20.0, 4.3] |
| All | centralSummary | bm25Diversify | 70 | 1 | 7 | -8.6 | [-17.1, -1.4] |
| All | centralSummaryProtected | bm25Flat | 70 | 2 | 10 | -11.4 | [-21.4, -2.9] |
| All | centralSummaryProtected | bm25Near | 70 | 7 | 8 | -1.4 | [-12.9, 10.0] |
| All | centralSummaryProtected | bm25Diversify | 70 | 1 | 3 | -2.9 | [-8.6, 2.9] |

Section records: 1527. Searchable text bytes: headings 159,026, leadSummary 724,271, centralSummary 783,586. These counts exclude the equal ordinary passage index and SQLite page overhead.
