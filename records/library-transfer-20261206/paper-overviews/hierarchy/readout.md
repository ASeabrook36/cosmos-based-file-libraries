# Scientific papers at 900 and 5,500 evidence tokens

The 85 published human questions cover 528,511 original paper tokens. 34 papers supply nested heading paths. Median authored section size was 255.5 tokens, with a 90th percentile of 769. 42 papers fit in one 5,500-token cited card. 0 papers share all true and synthetic boundaries. Question scope identifies the paper for every arm. One human source-highlight path must be completely visible. Fifteen questions lack a complete text label. Rendering and costs retain all 85.

The fixed and authored direct readers rank the full content of each node and return it whole when affordable, using a common small search window for an anchored excerpt otherwise. Whole-only rows skip unaffordable nodes. Hierarchical readers share the same 190-token search leaves, then try their enclosing parents largest first. The titled-leaf version repeats the genuine section path for ranking. The matched tree moves exactly the same character-length subtrees and preserves their depths and fanout. It does not add artificial titles.

## All at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 27/70 | 22/71 | 24/57 | 900.0 | 0 | 85/85 | 85 / 500 | 5.02 |
| fixed5000 | 30/70 | 28/71 | 25/57 | 900 | 0 | 0/85 | 0 / — | 6.81 |
| authorSection | 37/70 | 35/71 | 33/57 | 899.7 | 0 | 76/79 | 72 / 285 | 4.92 |
| authorSectionTitled | 37/70 | 35/71 | 32/57 | 899.6 | 0 | 78/78 | 73 / 283 | 3.39 |
| matchedSection | 23/70 | 18/71 | 27/57 | 899.8 | 0 | 68/83 | 68 / 293 | 5.7 |
| authorAllLevels | 39/70 | 36/71 | 32/57 | 899.8 | 0 | 75/81 | 70 / 301.5 | 3.37 |
| wholeAuthorAllLevels | 37/70 | 37/71 | 31/57 | 862.5 | 0 | 85/0 | 0 / — | 6.44 |
| paperIfFitsElse500 | 27/70 | 22/71 | 24/57 | 900.0 | 0 | 85/85 | 85 / 500 | 6.04 |
| leafOnly | 29/70 | 20/71 | 28/57 | 899.9 | 0 | 85/84 | 53 / 190 | 5.6 |
| wholeFixed500 | 22/70 | 19/71 | 20/57 | 707.8 | 0 | 85/0 | 0 / — | 6.49 |
| wholeFixed5000 | 1/70 | 1/71 | 0/57 | 87.0 | 0 | 11/0 | 0 / — | 4.13 |
| wholeAuthorSection | 37/70 | 37/71 | 32/57 | 861.1 | 0 | 85/0 | 0 / — | 4.79 |
| fixedTree | 23/70 | 21/71 | 20/57 | 900.0 | 0 | 85/84 | 85 / 500 | 7.37 |
| matchedTree | 23/70 | 20/71 | 24/57 | 899.7 | 0 | 72/83 | 71 / 341 | 6.19 |
| authorTree | 29/70 | 27/71 | 24/57 | 900.0 | 0 | 74/84 | 70 / 346 | 5.53 |
| authorTitledLeafTree | 34/70 | 31/71 | 27/57 | 900.0 | 0 | 75/84 | 71 / 335 | 4.09 |

## Synthesis at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 8/22 | 8/22 | 5/17 | 900 | 0 | 25/25 | 25 / 500 | 3.31 |
| fixed5000 | 8/22 | 7/22 | 5/17 | 900 | 0 | 0/25 | 0 / — | 6.15 |
| authorSection | 12/22 | 12/22 | 10/17 | 899.8 | 0 | 22/24 | 22 / 272.5 | 4.21 |
| authorSectionTitled | 12/22 | 12/22 | 9/17 | 899.7 | 0 | 24/23 | 23 / 264 | 3.47 |
| matchedSection | 7/22 | 7/22 | 7/17 | 900 | 0 | 22/25 | 22 / 290.5 | 5.07 |
| authorAllLevels | 13/22 | 13/22 | 10/17 | 900 | 0 | 22/25 | 22 / 337 | 3.27 |
| wholeAuthorAllLevels | 12/22 | 12/22 | 9/17 | 870.2 | 0 | 25/0 | 0 / — | 5.48 |
| paperIfFitsElse500 | 8/22 | 8/22 | 5/17 | 900 | 0 | 25/25 | 25 / 500 | 5.72 |
| leafOnly | 6/22 | 5/22 | 6/17 | 900 | 0 | 25/25 | 15 / 190 | 5.05 |
| wholeFixed500 | 7/22 | 7/22 | 4/17 | 728.6 | 0 | 25/0 | 0 / — | 5.3 |
| wholeFixed5000 | 1/22 | 1/22 | 0/17 | 81.6 | 0 | 3/0 | 0 / — | 3.75 |
| wholeAuthorSection | 13/22 | 13/22 | 10/17 | 866 | 0 | 25/0 | 0 / — | 2.91 |
| fixedTree | 6/22 | 6/22 | 5/17 | 900 | 0 | 25/25 | 25 / 500 | 5.85 |
| matchedTree | 8/22 | 8/22 | 7/17 | 900 | 0 | 23/25 | 22 / 328 | 4.91 |
| authorTree | 7/22 | 6/22 | 5/17 | 900 | 0 | 23/25 | 21 / 382.5 | 4.95 |
| authorTitledLeafTree | 10/22 | 9/22 | 7/17 | 900 | 0 | 23/25 | 21 / 375 | 3.01 |

## Bounded lists at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 19/48 | 14/49 | 19/40 | 900.0 | 0 | 60/60 | 60 / 500 | 5.49 |
| fixed5000 | 22/48 | 21/49 | 20/40 | 900 | 0 | 0/60 | 0 / — | 7.58 |
| authorSection | 25/48 | 23/49 | 23/40 | 899.6 | 0 | 54/55 | 50 / 285 | 5.41 |
| authorSectionTitled | 25/48 | 23/49 | 23/40 | 899.6 | 0 | 54/55 | 50 / 285 | 3.34 |
| matchedSection | 16/48 | 11/49 | 20/40 | 899.7 | 0 | 46/58 | 46 / 297 | 6.1 |
| authorAllLevels | 26/48 | 23/49 | 22/40 | 899.8 | 0 | 53/56 | 48 / 290 | 4.24 |
| wholeAuthorAllLevels | 25/48 | 25/49 | 22/40 | 859.3 | 0 | 60/0 | 0 / — | 7.15 |
| paperIfFitsElse500 | 19/48 | 14/49 | 19/40 | 900.0 | 0 | 60/60 | 60 / 500 | 6.14 |
| leafOnly | 23/48 | 15/49 | 22/40 | 899.8 | 0 | 60/59 | 38 / 190 | 6.06 |
| wholeFixed500 | 15/48 | 12/49 | 16/40 | 699.2 | 0 | 60/0 | 0 / — | 6.84 |
| wholeFixed5000 | 0/48 | 0/49 | 0/40 | 89.2 | 0 | 8/0 | 0 / — | 4.32 |
| wholeAuthorSection | 24/48 | 24/49 | 22/40 | 859.1 | 0 | 60/0 | 0 / — | 5.81 |
| fixedTree | 17/48 | 15/49 | 15/40 | 900.0 | 0 | 60/59 | 60 / 500 | 8.28 |
| matchedTree | 15/48 | 12/49 | 17/40 | 899.6 | 0 | 49/58 | 49 / 355 | 6.42 |
| authorTree | 22/48 | 21/49 | 19/40 | 900.0 | 0 | 51/59 | 49 / 332 | 6.32 |
| authorTitledLeafTree | 24/48 | 22/49 | 20/40 | 900.0 | 0 | 52/59 | 50 / 331.5 | 4.53 |

## Nested paths at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 10/27 | 8/28 | 8/22 | 900.0 | 0 | 34/34 | 34 / 500 | 5.36 |
| fixed5000 | 12/27 | 11/28 | 10/22 | 900 | 0 | 0/34 | 0 / — | 7.02 |
| authorSection | 13/27 | 12/28 | 13/22 | 899.5 | 0 | 30/31 | 30 / 244 | 4.9 |
| authorSectionTitled | 13/27 | 12/28 | 12/22 | 899.5 | 0 | 31/31 | 31 / 238 | 4.32 |
| matchedSection | 6/27 | 6/28 | 7/22 | 899.8 | 0 | 29/33 | 29 / 289 | 6.05 |
| authorAllLevels | 15/27 | 13/28 | 12/22 | 899.8 | 0 | 29/33 | 28 / 333 | 4.71 |
| wholeAuthorAllLevels | 16/27 | 16/28 | 13/22 | 865.5 | 0 | 34/0 | 0 / — | 9.36 |
| paperIfFitsElse500 | 10/27 | 8/28 | 8/22 | 900.0 | 0 | 34/34 | 34 / 500 | 6.76 |
| leafOnly | 9/27 | 6/28 | 9/22 | 900 | 0 | 34/34 | 24 / 190 | 5.76 |
| wholeFixed500 | 8/27 | 7/28 | 6/22 | 695.9 | 0 | 34/0 | 0 / — | 7.21 |
| wholeFixed5000 | 0/27 | 0/28 | 0/22 | 72.7 | 0 | 4/0 | 0 / — | 4.42 |
| wholeAuthorSection | 16/27 | 16/28 | 14/22 | 862.1 | 0 | 34/0 | 0 / — | 5.71 |
| fixedTree | 8/27 | 8/28 | 7/22 | 900 | 0 | 34/34 | 34 / 500 | 7.49 |
| matchedTree | 10/27 | 9/28 | 10/22 | 900 | 0 | 31/34 | 31 / 399 | 6.42 |
| authorTree | 11/27 | 11/28 | 9/22 | 900 | 0 | 31/34 | 30 / 425 | 6.04 |
| authorTitledLeafTree | 12/27 | 12/28 | 10/22 | 900 | 0 | 31/34 | 30 / 426 | 4.4 |

## Flat sections at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 17/43 | 14/43 | 16/35 | 900 | 0 | 51/51 | 51 / 500 | 4.92 |
| fixed5000 | 18/43 | 17/43 | 15/35 | 900 | 0 | 0/51 | 0 / — | 6.65 |
| authorSection | 24/43 | 23/43 | 20/35 | 899.8 | 0 | 46/48 | 42 / 295 | 4.98 |
| authorSectionTitled | 24/43 | 23/43 | 20/35 | 899.8 | 0 | 47/47 | 42 / 298.5 | 3.31 |
| matchedSection | 17/43 | 12/43 | 20/35 | 899.8 | 0 | 39/50 | 39 / 295 | 5.55 |
| authorAllLevels | 24/43 | 23/43 | 20/35 | 899.8 | 0 | 46/48 | 42 / 295 | 3.3 |
| wholeAuthorAllLevels | 21/43 | 21/43 | 18/35 | 860.5 | 0 | 51/0 | 0 / — | 5.29 |
| paperIfFitsElse500 | 17/43 | 14/43 | 16/35 | 900 | 0 | 51/51 | 51 / 500 | 5.82 |
| leafOnly | 20/43 | 14/43 | 19/35 | 899.8 | 0 | 51/50 | 29 / 190 | 5.35 |
| wholeFixed500 | 14/43 | 12/43 | 14/35 | 715.8 | 0 | 51/0 | 0 / — | 6.11 |
| wholeFixed5000 | 1/43 | 1/43 | 0/35 | 96.5 | 0 | 7/0 | 0 / — | 3.96 |
| wholeAuthorSection | 21/43 | 21/43 | 18/35 | 860.5 | 0 | 51/0 | 0 / — | 3.47 |
| fixedTree | 15/43 | 13/43 | 13/35 | 900.0 | 0 | 51/50 | 51 / 500 | 7.16 |
| matchedTree | 13/43 | 11/43 | 14/35 | 899.5 | 0 | 41/49 | 40 / 334 | 6.12 |
| authorTree | 18/43 | 16/43 | 15/35 | 900.0 | 0 | 43/50 | 40 / 324 | 5.51 |
| authorTitledLeafTree | 22/43 | 19/43 | 17/35 | 900.0 | 0 | 44/50 | 41 / 321 | 4.07 |

## Paper fits at 5500 at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 14/36 | 12/36 | 12/32 | 900.0 | 0 | 42/42 | 42 / 500 | 4.97 |
| fixed5000 | 20/36 | 19/36 | 17/32 | 900 | 0 | 0/42 | 0 / — | 6.59 |
| authorSection | 24/36 | 22/36 | 21/32 | 899.5 | 0 | 40/38 | 38 / 287 | 4.93 |
| authorSectionTitled | 24/36 | 22/36 | 21/32 | 899.5 | 0 | 40/38 | 38 / 285 | 3.44 |
| matchedSection | 15/36 | 11/36 | 18/32 | 900 | 0 | 35/42 | 35 / 278 | 5.71 |
| authorAllLevels | 25/36 | 22/36 | 21/32 | 899.8 | 0 | 40/40 | 38 / 313.5 | 3.6 |
| wholeAuthorAllLevels | 22/36 | 22/36 | 19/32 | 861.5 | 0 | 42/0 | 0 / — | 5.26 |
| paperIfFitsElse500 | 14/36 | 12/36 | 12/32 | 900.0 | 0 | 42/42 | 42 / 500 | 5.06 |
| leafOnly | 18/36 | 13/36 | 19/32 | 899.8 | 0 | 42/41 | 29 / 190 | 5.31 |
| wholeFixed500 | 13/36 | 12/36 | 11/32 | 705 | 0 | 42/0 | 0 / — | 5.34 |
| wholeFixed5000 | 1/36 | 1/36 | 0/32 | 162.1 | 0 | 10/0 | 0 / — | 3.5 |
| wholeAuthorSection | 22/36 | 22/36 | 19/32 | 864.7 | 0 | 42/0 | 0 / — | 4.09 |
| fixedTree | 13/36 | 11/36 | 12/32 | 900.0 | 0 | 42/41 | 42 / 500 | 7.15 |
| matchedTree | 13/36 | 11/36 | 14/32 | 900 | 0 | 35/42 | 34 / 320 | 6.29 |
| authorTree | 20/36 | 18/36 | 17/32 | 900.0 | 0 | 39/41 | 37 / 331 | 5.52 |
| authorTitledLeafTree | 21/36 | 19/36 | 18/32 | 900.0 | 0 | 38/41 | 36 / 323.5 | 4.08 |

## Paper exceeds 5500 at 900 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 13/34 | 10/35 | 12/25 | 900 | 0 | 43/43 | 43 / 500 | 5.11 |
| fixed5000 | 10/34 | 9/35 | 8/25 | 900 | 0 | 0/43 | 0 / — | 6.95 |
| authorSection | 13/34 | 13/35 | 12/25 | 899.8 | 0 | 36/41 | 34 / 263 | 4.92 |
| authorSectionTitled | 13/34 | 13/35 | 11/25 | 899.7 | 0 | 38/40 | 35 / 266 | 3.3 |
| matchedSection | 8/34 | 7/35 | 9/25 | 899.6 | 0 | 33/41 | 33 / 297 | 5.68 |
| authorAllLevels | 14/34 | 14/35 | 11/25 | 899.8 | 0 | 35/41 | 32 / 293 | 3.37 |
| wholeAuthorAllLevels | 15/34 | 15/35 | 12/25 | 863.4 | 0 | 43/0 | 0 / — | 8.55 |
| paperIfFitsElse500 | 13/34 | 10/35 | 12/25 | 900 | 0 | 43/43 | 43 / 500 | 6.98 |
| leafOnly | 11/34 | 7/35 | 9/25 | 900 | 0 | 43/43 | 24 / 190 | 5.87 |
| wholeFixed500 | 9/34 | 7/35 | 9/25 | 710.6 | 0 | 43/0 | 0 / — | 7.45 |
| wholeFixed5000 | 0/34 | 0/35 | 0/25 | 13.7 | 0 | 1/0 | 0 / — | 4.62 |
| wholeAuthorSection | 15/34 | 15/35 | 13/25 | 857.7 | 0 | 43/0 | 0 / — | 5.86 |
| fixedTree | 10/34 | 10/35 | 8/25 | 900 | 0 | 43/43 | 43 / 500 | 7.46 |
| matchedTree | 10/34 | 9/35 | 10/25 | 899.5 | 0 | 37/41 | 37 / 391.5 | 6.14 |
| authorTree | 9/34 | 9/35 | 7/25 | 900 | 0 | 35/43 | 33 / 418 | 5.87 |
| authorTitledLeafTree | 13/34 | 12/35 | 9/25 | 900 | 0 | 37/43 | 35 / 418 | 4.45 |

## All at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 66/70 | 66/71 | 54/57 | 4798.2 | 39 | 85/39 | 85 / 500 | 6.26 |
| fixed5000 | 63/70 | 63/71 | 53/57 | 4521.9 | 42 | 85/29 | 85 / 4707.5 | 5.12 |
| authorSection | 67/70 | 66/71 | 55/57 | 4826.3 | 39 | 85/45 | 85 / 312.5 | 12.3 |
| authorSectionTitled | 68/70 | 67/71 | 56/57 | 4826.3 | 39 | 85/45 | 85 / 313 | 15.53 |
| matchedSection | 66/70 | 66/71 | 53/57 | 4836.5 | 39 | 85/43 | 85 / 302 | 18.83 |
| authorAllLevels | 67/70 | 67/71 | 54/57 | 4820.1 | 39 | 85/44 | 85 / 372 | 7.38 |
| wholeAuthorAllLevels | 66/70 | 67/71 | 54/57 | 4775.4 | 39 | 85/0 | 0 / — | 4.81 |
| paperIfFitsElse500 | 66/70 | 66/71 | 54/57 | 4751.1 | 42 | 85/37 | 43 / 500 | 2.34 |
| leafOnly | 64/70 | 64/71 | 52/57 | 4865.9 | 36 | 85/24 | 85 / 190 | 29.74 |
| wholeFixed500 | 66/70 | 66/71 | 54/57 | 4711.1 | 39 | 85/0 | 0 / — | 8.94 |
| wholeFixed5000 | 61/70 | 60/71 | 51/57 | 4218.4 | 42 | 85/0 | 0 / — | 3.69 |
| wholeAuthorSection | 65/70 | 66/71 | 53/57 | 4775.2 | 39 | 85/0 | 0 / — | 8.0 |
| fixedTree | 65/70 | 66/71 | 53/57 | 4754.1 | 38 | 85/42 | 85 / 1902 | 10.44 |
| matchedTree | 61/70 | 61/71 | 51/57 | 4755.3 | 4 | 85/42 | 85 / 403 | 17.73 |
| authorTree | 64/70 | 65/71 | 51/57 | 4764.2 | 12 | 85/44 | 85 / 418 | 17.63 |
| authorTitledLeafTree | 63/70 | 64/71 | 51/57 | 4764.2 | 12 | 85/44 | 85 / 416 | 13.84 |

## Synthesis at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 20/22 | 19/22 | 15/17 | 4812.2 | 11 | 25/12 | 25 / 500 | 3.66 |
| fixed5000 | 19/22 | 19/22 | 16/17 | 4737.1 | 11 | 25/12 | 25 / 5000 | 4.17 |
| authorSection | 21/22 | 19/22 | 16/17 | 4844.1 | 11 | 25/14 | 25 / 331 | 11.86 |
| authorSectionTitled | 22/22 | 20/22 | 17/17 | 4844.1 | 11 | 25/14 | 25 / 333.5 | 14.44 |
| matchedSection | 21/22 | 21/22 | 16/17 | 4855.4 | 11 | 25/14 | 25 / 320 | 16.06 |
| authorAllLevels | 20/22 | 19/22 | 15/17 | 4833.1 | 11 | 25/14 | 25 / 394 | 8.93 |
| wholeAuthorAllLevels | 20/22 | 20/22 | 15/17 | 4803.0 | 11 | 25/0 | 0 / — | 3.64 |
| paperIfFitsElse500 | 20/22 | 19/22 | 15/17 | 4767.6 | 11 | 25/12 | 14 / 500 | 3.07 |
| leafOnly | 18/22 | 18/22 | 13/17 | 4869.8 | 9 | 25/10 | 25 / 190 | 26.22 |
| wholeFixed500 | 20/22 | 19/22 | 15/17 | 4717.4 | 11 | 25/0 | 0 / — | 6.4 |
| wholeFixed5000 | 18/22 | 18/22 | 15/17 | 4323.8 | 11 | 25/0 | 0 / — | 3.07 |
| wholeAuthorSection | 19/22 | 19/22 | 14/17 | 4792.8 | 11 | 25/0 | 0 / — | 6.82 |
| fixedTree | 21/22 | 21/22 | 16/17 | 4773.2 | 10 | 25/14 | 25 / 3397 | 12.47 |
| matchedTree | 19/22 | 19/22 | 15/17 | 4778.2 | 1 | 25/14 | 25 / 438 | 16.09 |
| authorTree | 19/22 | 19/22 | 14/17 | 4778.3 | 4 | 25/14 | 25 / 440 | 15.87 |
| authorTitledLeafTree | 19/22 | 19/22 | 14/17 | 4778.3 | 4 | 25/14 | 25 / 434.5 | 13.84 |

## Bounded lists at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 46/48 | 47/49 | 39/40 | 4792.3 | 28 | 60/27 | 60 / 500 | 8.61 |
| fixed5000 | 44/48 | 44/49 | 37/40 | 4432.2 | 31 | 60/17 | 60 / 4457.5 | 5.27 |
| authorSection | 46/48 | 47/49 | 39/40 | 4818.8 | 28 | 60/31 | 60 / 306 | 12.95 |
| authorSectionTitled | 46/48 | 47/49 | 39/40 | 4818.9 | 28 | 60/31 | 60 / 306 | 18.17 |
| matchedSection | 45/48 | 45/49 | 37/40 | 4828.6 | 28 | 60/29 | 60 / 301.5 | 22.22 |
| authorAllLevels | 47/48 | 48/49 | 39/40 | 4814.7 | 28 | 60/30 | 60 / 364 | 7.37 |
| wholeAuthorAllLevels | 46/48 | 47/49 | 39/40 | 4763.9 | 28 | 60/0 | 0 / — | 4.88 |
| paperIfFitsElse500 | 46/48 | 47/49 | 39/40 | 4744.3 | 31 | 60/25 | 29 / 500 | 0.04 |
| leafOnly | 46/48 | 46/49 | 39/40 | 4864.3 | 27 | 60/14 | 60 / 190 | 32.3 |
| wholeFixed500 | 46/48 | 47/49 | 39/40 | 4708.4 | 28 | 60/0 | 0 / — | 9.1 |
| wholeFixed5000 | 43/48 | 42/49 | 36/40 | 4174.5 | 31 | 60/0 | 0 / — | 4.0 |
| wholeAuthorSection | 46/48 | 47/49 | 39/40 | 4767.9 | 28 | 60/0 | 0 / — | 8.47 |
| fixedTree | 44/48 | 45/49 | 37/40 | 4746.1 | 28 | 60/28 | 60 / 974.5 | 8.41 |
| matchedTree | 42/48 | 42/49 | 36/40 | 4745.8 | 3 | 60/28 | 60 / 391 | 17.95 |
| authorTree | 45/48 | 46/49 | 37/40 | 4758.3 | 8 | 60/30 | 60 / 396.5 | 17.78 |
| authorTitledLeafTree | 44/48 | 45/49 | 37/40 | 4758.3 | 8 | 60/30 | 60 / 389 | 14.01 |

## Nested paths at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 25/27 | 26/28 | 21/22 | 5005.1 | 11 | 34/20 | 34 / 500 | 6.1 |
| fixed5000 | 25/27 | 25/28 | 20/22 | 4651.7 | 11 | 34/16 | 34 / 5000 | 14.26 |
| authorSection | 25/27 | 26/28 | 21/22 | 5028.8 | 11 | 34/22 | 34 / 296 | 15.33 |
| authorSectionTitled | 26/27 | 27/28 | 22/22 | 5028.8 | 11 | 34/22 | 34 / 296 | 22.1 |
| matchedSection | 25/27 | 26/28 | 20/22 | 5037.6 | 11 | 34/23 | 34 / 287 | 23.32 |
| authorAllLevels | 26/27 | 27/28 | 21/22 | 5013.3 | 11 | 34/21 | 34 / 504.5 | 18.31 |
| wholeAuthorAllLevels | 26/27 | 27/28 | 21/22 | 4963.4 | 11 | 34/0 | 0 / — | 8.78 |
| paperIfFitsElse500 | 25/27 | 26/28 | 21/22 | 4971.6 | 11 | 34/20 | 23 / 500 | 4.51 |
| leafOnly | 24/27 | 25/28 | 20/22 | 5043.3 | 10 | 34/13 | 34 / 190 | 33.72 |
| wholeFixed500 | 25/27 | 26/28 | 21/22 | 4895.1 | 11 | 34/0 | 0 / — | 9.93 |
| wholeFixed5000 | 24/27 | 23/28 | 19/22 | 4181.9 | 11 | 34/0 | 0 / — | 4.44 |
| wholeAuthorSection | 26/27 | 27/28 | 21/22 | 4970.1 | 11 | 34/0 | 0 / — | 19.05 |
| fixedTree | 25/27 | 26/28 | 20/22 | 4974.5 | 9 | 34/22 | 34 / 576 | 18.8 |
| matchedTree | 25/27 | 26/28 | 21/22 | 4988.7 | 3 | 34/22 | 34 / 638 | 21.16 |
| authorTree | 26/27 | 27/28 | 21/22 | 4991.2 | 6 | 34/23 | 34 / 616 | 21.43 |
| authorTitledLeafTree | 25/27 | 26/28 | 21/22 | 4991.2 | 6 | 34/23 | 34 / 589 | 17.53 |

## Flat sections at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 41/43 | 40/43 | 33/35 | 4660.2 | 28 | 51/19 | 51 / 500 | 6.26 |
| fixed5000 | 38/43 | 38/43 | 33/35 | 4435.4 | 31 | 51/13 | 51 / 4418 | 3.74 |
| authorSection | 42/43 | 40/43 | 34/35 | 4691.3 | 28 | 51/23 | 51 / 324.5 | 10.35 |
| authorSectionTitled | 42/43 | 40/43 | 34/35 | 4691.3 | 28 | 51/23 | 51 / 325 | 14.09 |
| matchedSection | 41/43 | 40/43 | 33/35 | 4702.4 | 28 | 51/20 | 51 / 319 | 16.06 |
| authorAllLevels | 41/43 | 40/43 | 33/35 | 4691.3 | 28 | 51/23 | 51 / 325 | 3.82 |
| wholeAuthorAllLevels | 40/43 | 40/43 | 33/35 | 4650.1 | 28 | 51/0 | 0 / — | 3.63 |
| paperIfFitsElse500 | 41/43 | 40/43 | 33/35 | 4604.2 | 31 | 51/17 | 20 / 500 | 0.03 |
| leafOnly | 40/43 | 39/43 | 32/35 | 4747.7 | 26 | 51/11 | 51 / 190 | 27.04 |
| wholeFixed500 | 41/43 | 40/43 | 33/35 | 4588.4 | 28 | 51/0 | 0 / — | 7.33 |
| wholeFixed5000 | 37/43 | 37/43 | 32/35 | 4242.8 | 31 | 51/0 | 0 / — | 3.56 |
| wholeAuthorSection | 39/43 | 39/43 | 32/35 | 4645.3 | 28 | 51/0 | 0 / — | 4.24 |
| fixedTree | 40/43 | 40/43 | 33/35 | 4607.1 | 29 | 51/20 | 51 / 2623 | 5.62 |
| matchedTree | 36/43 | 35/43 | 30/35 | 4599.7 | 1 | 51/20 | 51 / 347 | 15.15 |
| authorTree | 38/43 | 38/43 | 30/35 | 4612.8 | 6 | 51/21 | 51 / 359 | 13.93 |
| authorTitledLeafTree | 38/43 | 38/43 | 30/35 | 4612.8 | 6 | 51/21 | 51 / 356 | 12.98 |

## Paper fits at 5500 at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 36/36 | 36/36 | 32/32 | 4089.3 | 39 | 42/2 | 42 / 500 | 5.0 |
| fixed5000 | 36/36 | 36/36 | 32/32 | 3997.5 | 42 | 42/0 | 42 / 3426 | 2.81 |
| authorSection | 36/36 | 36/36 | 32/32 | 4136.8 | 39 | 42/3 | 42 / 287 | 5.92 |
| authorSectionTitled | 36/36 | 36/36 | 32/32 | 4136.8 | 39 | 42/3 | 42 / 289 | 9.29 |
| matchedSection | 36/36 | 36/36 | 32/32 | 4157.6 | 39 | 42/2 | 42 / 281 | 11.49 |
| authorAllLevels | 36/36 | 36/36 | 32/32 | 4124.2 | 39 | 42/3 | 42 / 320 | 4.98 |
| wholeAuthorAllLevels | 36/36 | 36/36 | 32/32 | 4102.6 | 39 | 42/0 | 0 / — | 2.74 |
| paperIfFitsElse500 | 36/36 | 36/36 | 32/32 | 3994.1 | 42 | 42/0 | 0 / — | 0.02 |
| leafOnly | 36/36 | 36/36 | 32/32 | 4251.4 | 36 | 42/0 | 42 / 190 | 20.18 |
| wholeFixed500 | 36/36 | 36/36 | 32/32 | 4071.2 | 39 | 42/0 | 0 / — | 6.99 |
| wholeFixed5000 | 36/36 | 36/36 | 32/32 | 3997.5 | 42 | 42/0 | 0 / — | 3.1 |
| wholeAuthorSection | 36/36 | 36/36 | 32/32 | 4115.2 | 39 | 42/0 | 0 / — | 4.36 |
| fixedTree | 36/36 | 36/36 | 32/32 | 3990.5 | 38 | 42/0 | 42 / 3876.5 | 2.71 |
| matchedTree | 32/36 | 32/36 | 30/32 | 3993.3 | 4 | 42/1 | 42 / 344.5 | 8.34 |
| authorTree | 33/36 | 33/36 | 29/32 | 4010.8 | 12 | 42/1 | 42 / 356 | 9.33 |
| authorTitledLeafTree | 33/36 | 33/36 | 29/32 | 4010.8 | 12 | 42/1 | 42 / 356 | 7.26 |

## Paper exceeds 5500 at 5,500 tokens

| Reader | All highlights | Full paragraphs | Exact answers | Mean rendered tokens | Entire paper | Questions with whole / cropped node | Expanded / median whole parent tokens | Median query ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fixed500 | 30/34 | 30/35 | 22/25 | 5490.5 | 0 | 43/37 | 43 / 500 | 13.11 |
| fixed5000 | 27/34 | 27/35 | 21/25 | 5034.2 | 0 | 43/29 | 43 / 5000 | 18.04 |
| authorSection | 31/34 | 30/35 | 23/25 | 5499.7 | 0 | 43/42 | 43 / 338.5 | 21.97 |
| authorSectionTitled | 32/34 | 31/35 | 24/25 | 5499.7 | 0 | 43/42 | 43 / 340 | 24.16 |
| matchedSection | 30/34 | 30/35 | 21/25 | 5499.6 | 0 | 43/41 | 43 / 329 | 27.67 |
| authorAllLevels | 31/34 | 31/35 | 22/25 | 5499.8 | 0 | 43/41 | 43 / 453.5 | 16.65 |
| wholeAuthorAllLevels | 30/34 | 31/35 | 22/25 | 5432.5 | 0 | 43/0 | 0 / — | 10.15 |
| paperIfFitsElse500 | 30/34 | 30/35 | 22/25 | 5490.5 | 0 | 43/37 | 43 / 500 | 12.49 |
| leafOnly | 28/34 | 28/35 | 20/25 | 5466.2 | 0 | 43/24 | 43 / 190 | 40.63 |
| wholeFixed500 | 30/34 | 30/35 | 22/25 | 5336.1 | 0 | 43/0 | 0 / — | 11.29 |
| wholeFixed5000 | 25/34 | 24/35 | 19/25 | 4434.2 | 0 | 43/0 | 0 / — | 4.47 |
| wholeAuthorSection | 29/34 | 30/35 | 21/25 | 5419.9 | 0 | 43/0 | 0 / — | 15.8 |
| fixedTree | 29/34 | 30/35 | 21/25 | 5499.9 | 0 | 43/42 | 43 / 500 | 20.92 |
| matchedTree | 29/34 | 29/35 | 21/25 | 5499.7 | 0 | 43/41 | 43 / 509 | 26.05 |
| authorTree | 31/34 | 32/35 | 22/25 | 5500 | 0 | 43/43 | 43 / 539.5 | 24.61 |
| authorTitledLeafTree | 30/34 | 31/35 | 22/25 | 5500 | 0 | 43/43 | 43 / 521 | 21.66 |

## What the comparison measures

Whole and cropped counts describe independent events. A question can contain both. Expansion means an intentionally opened whole node extends beyond its locator. Indexing elapsed includes all shared models and local cache hits. Query elapsed estimates add one locally measured question embedding, required rankings and the measured packet rendering. Served tokens include original citations and source text. The whole-node-only controls underfill when a ranked node exceeds the allowance. All remaining comparisons share the same maximum, with actual amounts displayed. Source alignment to a published highlight cannot establish answer-model accuracy or recognize every legitimate alternative proof. Within-file paper questions do not test corpus-wide routing. The original data supplies two general contribution questions.
