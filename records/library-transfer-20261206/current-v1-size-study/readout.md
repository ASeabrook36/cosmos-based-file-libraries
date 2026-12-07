# Production chunk-size comparison

All settings use the same existing parser, native chunker, carried headings, hybrid ranking, file scope and 900-token cap. Each count indicates an opening packet with a complete known source proof after the same formatting normalization. The final row is the separate named-file B replication. Native answers are a separate measurement.

| Panel | Scorable/all | 500 | 425 | 190 | 500 adjacent | 425 adjacent | 190 adjacent |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Primary | 36/36 | 25 | 26 | 25 | 25 | 25 | 27 |
| Authored-unscoped | 34/34 | 26 | 27 | 26 | 25 | 27 | 25 |
| Published-C | 36/48 | 22 | 25 | 23 | 20 | 25 | 24 |
| U1 | 28/29 | 16 | 16 | 14 | 16 | 19 | 18 |
| U2 | 35/35 | 20 | 23 | 21 | 19 | 23 | 22 |
| Published-B | 36/48 | 27 | 28 | 28 | 27 | 28 | 29 |

## Index entries

| Panel | 500 | 425 | 190 | 190/500 |
| --- | --- | --- | --- | --- |
| Primary | 240 | 255 | 424 | 1.77 |
| Authored-unscoped | 288 | 322 | 623 | 2.16 |
| Published-C | 302 | 338 | 661 | 2.19 |
| U1 | 824 | 916 | 1794 | 2.18 |
| U2 | 826 | 943 | 1892 | 2.29 |
| Published-B | 267 | 303 | 576 | 2.16 |

Each native chunk contributes one vector index entry. A shorter target can increase ingestion and index costs even when the answerer's packet remains capped at the same size. No Azure indexing costs were measured.

## Paired outcomes by library

| Panel | Setting | Baseline | Wins | Losses | Net pp | 95% source-cluster interval | Mean packet-token change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Primary | v425 | v500 | 1 | 0 | 2.78 | [0.0, 8.33] | 0.0 |
| Primary | v425Nearby | v500Nearby | 1 | 1 | 0 | [0.0, 0.0] | -0.3 |
| Primary | v190 | v500 | 2 | 2 | 0 | [-11.11, 11.11] | -1.4 |
| Primary | v190Nearby | v500Nearby | 3 | 1 | 5.56 | [-5.56, 13.89] | -1.2 |
| Authored-unscoped | v425 | v500 | 2 | 1 | 2.94 | [-6.25, 14.29] | 0.3 |
| Authored-unscoped | v425Nearby | v500Nearby | 2 | 0 | 5.88 | [0.0, 15.38] | 1 |
| Authored-unscoped | v190 | v500 | 3 | 3 | 0 | [-12.12, 11.76] | -0.9 |
| Authored-unscoped | v190Nearby | v500Nearby | 3 | 3 | 0 | [-12.12, 12.12] | 0.8 |
| Published-C | v425 | v500 | 4 | 1 | 8.33 | [-3.12, 23.53] | 4.9 |
| Published-C | v425Nearby | v500Nearby | 6 | 1 | 13.89 | [5.26, 25.0] | 4.3 |
| Published-C | v190 | v500 | 3 | 2 | 2.78 | [-8.82, 14.71] | 14.4 |
| Published-C | v190Nearby | v500Nearby | 5 | 1 | 11.11 | [0.0, 23.53] | 14.4 |
| U1 | v425 | v500 | 2 | 2 | 0 | [-13.79, 14.29] | 0 |
| U1 | v425Nearby | v500Nearby | 4 | 1 | 10.71 | [-3.57, 27.59] | 0.2 |
| U1 | v190 | v500 | 2 | 4 | -7.14 | [-27.59, 10.71] | -2.3 |
| U1 | v190Nearby | v500Nearby | 4 | 2 | 7.14 | [-6.67, 21.75] | -0.2 |
| U2 | v425 | v500 | 3 | 0 | 8.57 | [0.0, 17.65] | -0.0 |
| U2 | v425Nearby | v500Nearby | 4 | 0 | 11.43 | [2.7, 22.22] | 0.2 |
| U2 | v190 | v500 | 4 | 3 | 2.86 | [-10.0, 15.15] | -0.8 |
| U2 | v190Nearby | v500Nearby | 6 | 3 | 8.57 | [-11.11, 26.32] | -0.3 |
| Published-B | v425 | v500 | 2 | 1 | 2.78 | [-5.88, 12.13] | 2.8 |
| Published-B | v425Nearby | v500Nearby | 2 | 1 | 2.78 | [-5.88, 12.12] | 2.8 |
| Published-B | v190 | v500 | 2 | 1 | 2.78 | [-5.88, 11.76] | 9.8 |
| Published-B | v190Nearby | v500Nearby | 2 | 0 | 5.56 | [0.0, 13.51] | 9.6 |
