# Original research-paper overview and list questions

All figures measure retrieval of independently annotated original source. There were no generated answers. Every arm receives the same selected complete paper and a 900-token evidence allowance.

## All

85 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 28/58 | 26/65 | 34/65 | 28/51 | 886.9 | 9.36 | 2.04 |
| nearby | 28/58 | 29/65 | 30/65 | 26/51 | 886.3 | 12.62 | 3.23 |
| raw425_neighbor | 27/58 | 29/65 | 31/65 | 23/51 | 886.4 | 12.33 | 3.24 |
| structure | 27/58 | 27/65 | 38/65 | 30/51 | 886.8 | 10.90 | 3.77 |
| diverseFlat | 25/58 | 23/65 | 28/65 | 26/51 | 888.2 | 10.05 | 2.49 |
| indexedSections | 20/58 | 19/65 | 26/65 | 18/51 | 887.2 | 9.05 | 2.75 |
| abstractThenFlat | 26/58 | 24/65 | 31/65 | 26/51 | 887.9 | 9.48 | 2.63 |

## Train

49 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 10/28 | 10/33 | 14/33 | 10/24 | 888.6 | 10.64 | 2.23 |
| nearby | 12/28 | 14/33 | 14/33 | 11/24 | 886.6 | 12.13 | 3.43 |
| raw425_neighbor | 12/28 | 14/33 | 15/33 | 10/24 | 886.8 | 12.20 | 3.80 |
| structure | 11/28 | 14/33 | 18/33 | 13/24 | 886.7 | 12.01 | 3.81 |
| diverseFlat | 9/28 | 9/33 | 11/33 | 9/24 | 889.2 | 14.25 | 2.79 |
| indexedSections | 6/28 | 7/33 | 11/33 | 5/24 | 887.8 | 10.41 | 2.85 |
| abstractThenFlat | 9/28 | 9/33 | 13/33 | 10/24 | 886.8 | 11.52 | 2.77 |

## Dev

36 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 18/30 | 16/32 | 20/32 | 18/27 | 884.7 | 7.46 | 1.85 |
| nearby | 16/30 | 15/32 | 16/32 | 15/27 | 885.9 | 12.67 | 2.91 |
| raw425_neighbor | 15/30 | 15/32 | 16/32 | 13/27 | 885.8 | 12.42 | 3.24 |
| structure | 16/30 | 13/32 | 20/32 | 17/27 | 886.9 | 9.24 | 3.64 |
| diverseFlat | 16/30 | 14/32 | 17/32 | 17/27 | 886.8 | 8.58 | 2.31 |
| indexedSections | 14/30 | 12/32 | 15/32 | 13/27 | 886.3 | 8.01 | 2.48 |
| abstractThenFlat | 17/30 | 15/32 | 18/32 | 16/27 | 889.3 | 8.60 | 2.37 |

## Contribution only

2 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 0/1 | 0/2 | 1/2 | 0/0 | 890.0 | 310.21 | 49.90 |
| nearby | 0/1 | 0/2 | 0/2 | 0/0 | 888.0 | 172.26 | 7.19 |
| raw425_neighbor | 0/1 | 1/2 | 1/2 | 0/0 | 888.5 | 21.45 | 4.31 |
| structure | 0/1 | 0/2 | 1/2 | 0/0 | 892.5 | 11.71 | 7.23 |
| diverseFlat | 0/1 | 0/2 | 1/2 | 0/0 | 895.5 | 12.39 | 3.72 |
| indexedSections | 0/1 | 0/2 | 1/2 | 0/0 | 885.0 | 9.21 | 2.95 |
| abstractThenFlat | 0/1 | 0/2 | 1/2 | 0/0 | 890.5 | 14.09 | 2.77 |

## Findings, contribution and limitations

25 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 8/18 | 8/20 | 10/20 | 7/15 | 886.0 | 14.10 | 1.66 |
| nearby | 7/18 | 8/20 | 8/20 | 6/15 | 887.2 | 13.67 | 3.77 |
| raw425_neighbor | 6/18 | 8/20 | 8/20 | 5/15 | 888.0 | 14.69 | 3.75 |
| structure | 7/18 | 8/20 | 11/20 | 8/15 | 884.7 | 13.03 | 4.65 |
| diverseFlat | 6/18 | 6/20 | 7/20 | 6/15 | 887.8 | 12.24 | 3.45 |
| indexedSections | 4/18 | 4/20 | 6/20 | 4/15 | 889.4 | 14.92 | 2.46 |
| abstractThenFlat | 6/18 | 6/20 | 8/20 | 6/15 | 886.9 | 11.52 | 2.79 |

## Bounded list

60 different papers and questions.

| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| flat | 20/40 | 18/45 | 24/45 | 21/36 | 887.3 | 8.86 | 2.13 |
| nearby | 21/40 | 21/45 | 22/45 | 20/36 | 886.0 | 12.38 | 3.17 |
| raw425_neighbor | 21/40 | 21/45 | 23/45 | 18/36 | 885.7 | 11.35 | 3.09 |
| structure | 20/40 | 19/45 | 27/45 | 22/36 | 887.7 | 9.53 | 3.55 |
| diverseFlat | 19/40 | 17/45 | 21/45 | 20/36 | 888.3 | 9.92 | 2.33 |
| indexedSections | 16/40 | 15/45 | 20/45 | 14/36 | 886.3 | 8.11 | 2.78 |
| abstractThenFlat | 20/40 | 18/45 | 23/45 | 20/36 | 888.3 | 9.19 | 2.48 |

- structure versus flat gained 4 and lost 5 among 58 questions with complete character highlights.
- structure versus nearby gained 6 and lost 7 among 58 questions with complete character highlights.
- structure versus raw425_neighbor gained 7 and lost 7 among 58 questions with complete character highlights.
- structure versus diverseFlat gained 5 and lost 3 among 58 questions with complete character highlights.
- diverseFlat versus flat gained 0 and lost 3 among 58 questions with complete character highlights.
- diverseFlat versus nearby gained 3 and lost 6 among 58 questions with complete character highlights.
- diverseFlat versus raw425_neighbor gained 5 and lost 7 among 58 questions with complete character highlights.
- indexedSections versus flat gained 1 and lost 9 among 58 questions with complete character highlights.
- indexedSections versus nearby gained 3 and lost 11 among 58 questions with complete character highlights.
- indexedSections versus raw425_neighbor gained 4 and lost 11 among 58 questions with complete character highlights.
- indexedSections versus diverseFlat gained 1 and lost 6 among 58 questions with complete character highlights.
- abstractThenFlat versus flat gained 0 and lost 2 among 58 questions with complete character highlights.
- abstractThenFlat versus nearby gained 4 and lost 6 among 58 questions with complete character highlights.
- abstractThenFlat versus raw425_neighbor gained 5 and lost 6 among 58 questions with complete character highlights.
- abstractThenFlat versus diverseFlat gained 1 and lost 0 among 58 questions with complete character highlights.
