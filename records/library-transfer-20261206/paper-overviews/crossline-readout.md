# Exact evidence with original heading and paragraph-spanning coordinates

Each cell divides successful cases by cases with the specified human source annotation. Fifteen of the 85 selected questions lack a complete located textual highlight path. The unmodified first source map and every original packet remain available.

## All

85 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 31/70 | 28/71 | 36/71 | 31/57 | 886.9 | 9.4 |
| nearby | 30/70 | 29/71 | 30/71 | 28/57 | 886.3 | 12.6 |
| raw425_neighbor | 32/70 | 30/71 | 32/71 | 24/57 | 886.4 | 12.3 |
| structure | 30/70 | 27/71 | 38/71 | 33/57 | 886.8 | 10.9 |
| diverseFlat | 27/70 | 25/71 | 30/71 | 29/57 | 888.2 | 10.1 |
| indexedSections | 20/70 | 19/71 | 26/71 | 18/57 | 887.2 | 9.0 |
| abstractThenFlat | 28/70 | 25/71 | 32/71 | 29/57 | 887.9 | 9.5 |

## Findings, limitations and contributions

25 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 9/22 | 9/22 | 11/22 | 9/17 | 886.0 | 14.1 |
| nearby | 8/22 | 8/22 | 8/22 | 8/17 | 887.2 | 13.7 |
| raw425_neighbor | 8/22 | 8/22 | 8/22 | 5/17 | 888.0 | 14.7 |
| structure | 8/22 | 8/22 | 11/22 | 9/17 | 884.7 | 13.0 |
| diverseFlat | 7/22 | 7/22 | 8/22 | 8/17 | 887.8 | 12.2 |
| indexedSections | 4/22 | 4/22 | 6/22 | 4/17 | 889.4 | 14.9 |
| abstractThenFlat | 6/22 | 6/22 | 8/22 | 8/17 | 886.9 | 11.5 |

## Bounded lists

60 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 22/48 | 19/49 | 25/49 | 22/40 | 887.3 | 8.9 |
| nearby | 22/48 | 21/49 | 22/49 | 20/40 | 886.0 | 12.4 |
| raw425_neighbor | 24/48 | 22/49 | 24/49 | 19/40 | 885.7 | 11.3 |
| structure | 22/48 | 19/49 | 27/49 | 24/40 | 887.7 | 9.5 |
| diverseFlat | 20/48 | 18/49 | 22/49 | 21/40 | 888.3 | 9.9 |
| indexedSections | 16/48 | 15/49 | 20/49 | 14/40 | 886.3 | 8.1 |
| abstractThenFlat | 22/48 | 19/49 | 24/49 | 21/40 | 888.3 | 9.2 |

## Train

49 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 13/38 | 12/39 | 16/39 | 13/30 | 888.6 | 10.6 |
| nearby | 14/38 | 14/39 | 14/39 | 13/30 | 886.6 | 12.1 |
| raw425_neighbor | 16/38 | 15/39 | 16/39 | 11/30 | 886.8 | 12.2 |
| structure | 14/38 | 14/39 | 18/39 | 16/30 | 886.7 | 12.0 |
| diverseFlat | 11/38 | 11/39 | 13/39 | 12/30 | 889.2 | 14.2 |
| indexedSections | 6/38 | 7/39 | 11/39 | 5/30 | 887.8 | 10.4 |
| abstractThenFlat | 11/38 | 10/39 | 14/39 | 13/30 | 886.8 | 11.5 |

## Dev

36 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 18/32 | 16/32 | 20/32 | 18/27 | 884.7 | 7.5 |
| nearby | 16/32 | 15/32 | 16/32 | 15/27 | 885.9 | 12.7 |
| raw425_neighbor | 16/32 | 15/32 | 16/32 | 13/27 | 885.8 | 12.4 |
| structure | 16/32 | 13/32 | 20/32 | 17/27 | 886.9 | 9.2 |
| diverseFlat | 16/32 | 14/32 | 17/32 | 17/27 | 886.8 | 8.6 |
| indexedSections | 14/32 | 12/32 | 15/32 | 13/27 | 886.3 | 8.0 |
| abstractThenFlat | 17/32 | 15/32 | 18/32 | 16/27 | 889.3 | 8.6 |

## One 190-token span

50 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 30/50 | 27/50 | 35/50 | 28/41 | 885.6 | 9.4 |
| nearby | 29/50 | 28/50 | 29/50 | 26/41 | 887.2 | 14.5 |
| raw425_neighbor | 29/50 | 27/50 | 29/50 | 23/41 | 885.9 | 12.4 |
| structure | 28/50 | 24/50 | 35/50 | 28/41 | 887.9 | 11.0 |
| diverseFlat | 26/50 | 24/50 | 29/50 | 26/41 | 888.2 | 9.9 |
| indexedSections | 20/50 | 18/50 | 25/50 | 18/41 | 888.4 | 9.3 |
| abstractThenFlat | 28/50 | 25/50 | 32/50 | 26/41 | 888.2 | 10.0 |

## Requires more than 190 contiguous tokens

20 original questions.

| Reader | Entire human highlight proof | Every complete source paragraph | All human paragraph locations | All exact extractive answer spans | Mean packet tokens | Median local query ms |
|---|---:|---:|---:|---:|---:|---:|
| flat | 1/20 | 1/20 | 1/20 | 3/16 | 888.9 | 7.2 |
| nearby | 1/20 | 1/20 | 1/20 | 2/16 | 883.7 | 12.4 |
| raw425_neighbor | 3/20 | 3/20 | 3/20 | 1/16 | 886.2 | 12.7 |
| structure | 2/20 | 2/20 | 2/20 | 5/16 | 885.7 | 9.5 |
| diverseFlat | 1/20 | 1/20 | 1/20 | 3/16 | 888.9 | 20.3 |
| indexedSections | 0/20 | 0/20 | 0/20 | 0/16 | 885.0 | 9.1 |
| abstractThenFlat | 0/20 | 0/20 | 0/20 | 3/16 | 888.2 | 8.9 |

## Paired exact-highlight differences

Intervals use 20,000 paired paper-level bootstrap draws, seed 20261206. No multiplicity adjustment.

| Reader | Compared with | Gains | Losses | Difference in percentage points | 95% interval |
|---|---|---:|---:|---:|---:|
| structure | flat | 6 | 7 | -1.4 | -11.4 to 8.6 |
| structure | nearby | 7 | 7 | 0.0 | -10.0 to 10.0 |
| structure | raw425_neighbor | 8 | 10 | -2.9 | -14.3 to 8.6 |
| structure | diverseFlat | 8 | 5 | 4.3 | -5.7 to 14.3 |
| diverseFlat | flat | 0 | 4 | -5.7 | -11.4 to -1.4 |
| diverseFlat | nearby | 5 | 8 | -4.3 | -14.3 to 5.7 |
| diverseFlat | raw425_neighbor | 7 | 12 | -7.1 | -18.6 to 4.3 |
| indexedSections | flat | 1 | 12 | -15.7 | -25.7 to -7.1 |
| indexedSections | nearby | 3 | 13 | -14.3 | -25.7 to -4.3 |
| indexedSections | raw425_neighbor | 4 | 16 | -17.1 | -28.6 to -5.7 |
| indexedSections | diverseFlat | 1 | 8 | -10.0 | -18.6 to -2.9 |
| abstractThenFlat | flat | 0 | 3 | -4.3 | -10.0 to 0.0 |
| abstractThenFlat | nearby | 5 | 7 | -2.9 | -12.9 to 7.1 |
| abstractThenFlat | raw425_neighbor | 6 | 10 | -5.7 | -17.1 to 5.7 |
| abstractThenFlat | diverseFlat | 2 | 1 | 1.4 | -2.9 to 7.1 |
