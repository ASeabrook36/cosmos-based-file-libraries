# Does the best chunk size follow the reader's token allowance?

Each cap uses exactly the same per-question index ranks. The table counts complete known evidence across 205 source-scorable questions. The six original samples retain 230 total questions. No model answers are included in this comparison.

| Cohort | Cap | Scorable/all | Ranked 190 | Ranked 425 | Ranked 500 | Adjacent 190 | Adjacent 425 | Adjacent 500 | Leading crop | Query-centered crop |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 450 | 205/230 | 110 | 118 | 108 | 115 | 120 | 109 | 106 | 108 |
| all | 650 | 205/230 | 132 | 132 | 126 | 136 | 128 | 120 | 114 | 117 |
| all | 900 | 205/230 | 137 | 145 | 136 | 145 | 147 | 132 | 123 | 133 |
| all | 1250 | 205/230 | 147 | 154 | 151 | 152 | 158 | 146 | 131 | 140 |
| all | 1800 | 205/230 | 158 | 165 | 163 | 159 | 166 | 160 | 142 | 155 |
| standalone | 450 | 63/64 | 29 | 27 | 27 | 29 | 27 | 25 | 25 | 26 |
| standalone | 650 | 63/64 | 34 | 31 | 32 | 37 | 31 | 29 | 29 | 30 |
| standalone | 900 | 63/64 | 35 | 39 | 36 | 40 | 42 | 35 | 32 | 38 |
| standalone | 1250 | 63/64 | 37 | 43 | 42 | 41 | 47 | 42 | 37 | 41 |
| standalone | 1800 | 63/64 | 41 | 44 | 44 | 42 | 48 | 47 | 40 | 46 |
| primary | 450 | 36/36 | 21 | 21 | 19 | 22 | 20 | 19 | 19 | 18 |
| primary | 650 | 36/36 | 25 | 26 | 24 | 24 | 21 | 21 | 21 | 21 |
| primary | 900 | 36/36 | 25 | 26 | 25 | 27 | 25 | 25 | 24 | 24 |
| primary | 1250 | 36/36 | 29 | 28 | 28 | 28 | 26 | 25 | 24 | 25 |
| primary | 1800 | 36/36 | 32 | 31 | 31 | 31 | 29 | 28 | 27 | 28 |
| unscoped | 450 | 34/34 | 19 | 24 | 24 | 24 | 24 | 24 | 23 | 24 |
| unscoped | 650 | 34/34 | 24 | 26 | 24 | 25 | 26 | 25 | 24 | 24 |
| unscoped | 900 | 34/34 | 26 | 27 | 26 | 25 | 27 | 25 | 25 | 25 |
| unscoped | 1250 | 34/34 | 26 | 28 | 29 | 27 | 29 | 27 | 26 | 26 |
| unscoped | 1800 | 34/34 | 28 | 30 | 30 | 28 | 30 | 29 | 27 | 29 |
| scope-c | 450 | 36/48 | 21 | 21 | 18 | 17 | 22 | 19 | 17 | 18 |
| scope-c | 650 | 36/48 | 23 | 21 | 20 | 23 | 23 | 19 | 17 | 18 |
| scope-c | 900 | 36/48 | 23 | 25 | 22 | 24 | 25 | 20 | 18 | 20 |
| scope-c | 1250 | 36/48 | 25 | 26 | 24 | 26 | 27 | 23 | 20 | 22 |
| scope-c | 1800 | 36/48 | 26 | 28 | 28 | 27 | 29 | 27 | 24 | 26 |
| u1 | 450 | 28/29 | 11 | 11 | 12 | 11 | 10 | 11 | 11 | 11 |
| u1 | 650 | 28/29 | 14 | 12 | 14 | 16 | 12 | 13 | 12 | 13 |
| u1 | 900 | 28/29 | 14 | 16 | 16 | 18 | 19 | 16 | 13 | 17 |
| u1 | 1250 | 28/29 | 15 | 18 | 18 | 18 | 20 | 19 | 15 | 19 |
| u1 | 1800 | 28/29 | 18 | 18 | 18 | 18 | 20 | 21 | 17 | 21 |
| u2 | 450 | 35/35 | 18 | 16 | 15 | 18 | 17 | 14 | 14 | 15 |
| u2 | 650 | 35/35 | 20 | 19 | 18 | 21 | 19 | 16 | 17 | 17 |
| u2 | 900 | 35/35 | 21 | 23 | 20 | 22 | 23 | 19 | 19 | 21 |
| u2 | 1250 | 35/35 | 22 | 25 | 24 | 23 | 27 | 23 | 22 | 22 |
| u2 | 1800 | 35/35 | 23 | 26 | 26 | 24 | 28 | 26 | 23 | 25 |
| scope-b | 450 | 36/48 | 20 | 25 | 20 | 23 | 27 | 22 | 22 | 22 |
| scope-b | 650 | 36/48 | 26 | 28 | 26 | 27 | 27 | 26 | 23 | 24 |
| scope-b | 900 | 36/48 | 28 | 28 | 27 | 29 | 28 | 27 | 24 | 26 |
| scope-b | 1250 | 36/48 | 30 | 29 | 28 | 30 | 29 | 29 | 24 | 26 |
| scope-b | 1800 | 36/48 | 31 | 32 | 30 | 31 | 30 | 29 | 24 | 26 |

## Prespecified rules versus a fixed target

These comparisons weight the five budgets equally for each question and resample connected source documents. The same question seen at five budgets remains one observation in the interval.

| Cohort | Mode | Rule | Fixed target | Questions | Wins/losses across budgets | Net pp | 95% source-cluster interval |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | Ranked | nearestHalf | 190 | 205 | 66/49 | 1.66 | [-1.89, 5.37] |
| all | Ranked | nearestHalf | 425 | 205 | 31/44 | -1.27 | [-3.22, 0.72] |
| all | Ranked | nearestHalf | 500 | 205 | 51/34 | 1.66 | [-0.37, 3.77] |
| all | Ranked | twoFit | 190 | 205 | 49/32 | 1.66 | [-1.06, 4.42] |
| all | Ranked | twoFit | 425 | 205 | 48/61 | -1.27 | [-4.04, 1.51] |
| all | Ranked | twoFit | 500 | 205 | 57/40 | 1.66 | [-0.74, 4.02] |
| all | Nearby | nearestHalf | 190 | 205 | 56/67 | -1.07 | [-4.47, 2.64] |
| all | Nearby | nearestHalf | 425 | 205 | 23/46 | -2.24 | [-3.98, -0.62] |
| all | Nearby | nearestHalf | 500 | 205 | 59/30 | 2.83 | [0.87, 4.98] |
| all | Nearby | twoFit | 190 | 205 | 42/45 | -0.29 | [-3.04, 2.67] |
| all | Nearby | twoFit | 425 | 205 | 45/60 | -1.46 | [-3.98, 0.87] |
| all | Nearby | twoFit | 500 | 205 | 66/29 | 3.61 | [1.53, 5.88] |
| standalone | Ranked | nearestHalf | 190 | 63 | 33/24 | 2.86 | [-5.67, 12.07] |
| standalone | Ranked | nearestHalf | 425 | 63 | 15/14 | 0.32 | [-3.67, 4.35] |
| standalone | Ranked | nearestHalf | 500 | 63 | 18/14 | 1.27 | [-3.17, 5.81] |
| standalone | Ranked | twoFit | 190 | 63 | 27/15 | 3.81 | [-2.81, 10.79] |
| standalone | Ranked | twoFit | 425 | 63 | 24/20 | 1.27 | [-4.12, 6.67] |
| standalone | Ranked | twoFit | 500 | 63 | 22/15 | 2.22 | [-2.77, 7.33] |
| standalone | Nearby | nearestHalf | 190 | 63 | 31/29 | 0.63 | [-7.46, 9.25] |
| standalone | Nearby | nearestHalf | 425 | 63 | 12/16 | -1.27 | [-4.84, 2.22] |
| standalone | Nearby | nearestHalf | 500 | 63 | 24/11 | 4.13 | [-0.61, 9.03] |
| standalone | Nearby | twoFit | 190 | 63 | 26/18 | 2.54 | [-3.93, 9.41] |
| standalone | Nearby | twoFit | 425 | 63 | 23/21 | 0.63 | [-4.44, 5.57] |
| standalone | Nearby | twoFit | 500 | 63 | 29/10 | 6.03 | [1.03, 11.25] |

## Serving the existing 500-token index

A leading or query-centered crop returns up to 425 original tokens from each already-ranked 500-token chunk, including its original heading. No additional embedding is created.

| Cohort | Cap | Method | Against | Questions | Wins/losses | 95% source-cluster interval | Mean token change |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 450 | centered425Serve | leading425Serve | 205 | 8/6 | [-2.65, 4.64] | -2.3 |
| all | 450 | centered425Serve | v425Nearby | 205 | 11/23 | [-11.73, -0.49] | -5.8 |
| all | 450 | centered425Serve | v500Nearby | 205 | 5/6 | [-3.72, 2.79] | -6.2 |
| all | 450 | leading425Serve | v500Nearby | 205 | 0/3 | [-3.3, 0.0] | -3.9 |
| all | 650 | centered425Serve | leading425Serve | 205 | 10/7 | [-2.55, 5.63] | 0.1 |
| all | 650 | centered425Serve | v425Nearby | 205 | 10/21 | [-10.53, -0.51] | -1.8 |
| all | 650 | centered425Serve | v500Nearby | 205 | 4/7 | [-4.37, 1.46] | -0.4 |
| all | 650 | leading425Serve | v500Nearby | 205 | 4/10 | [-7.0, 0.55] | -0.5 |
| all | 900 | centered425Serve | leading425Serve | 205 | 16/6 | [0.48, 9.48] | -0.7 |
| all | 900 | centered425Serve | v425Nearby | 205 | 5/19 | [-11.17, -2.78] | -3.2 |
| all | 900 | centered425Serve | v500Nearby | 205 | 8/7 | [-2.62, 3.9] | -1.8 |
| all | 900 | leading425Serve | v500Nearby | 205 | 3/12 | [-8.22, -0.93] | -1.1 |
| all | 1250 | centered425Serve | leading425Serve | 205 | 15/6 | [0.0, 8.74] | 0.6 |
| all | 1250 | centered425Serve | v425Nearby | 205 | 3/21 | [-13.5, -4.42] | -0.8 |
| all | 1250 | centered425Serve | v500Nearby | 205 | 1/7 | [-5.7, -0.48] | -1.2 |
| all | 1250 | leading425Serve | v500Nearby | 205 | 2/17 | [-12.25, -3.05] | -1.8 |
| all | 1800 | centered425Serve | leading425Serve | 205 | 18/5 | [2.3, 10.64] | 0.2 |
| all | 1800 | centered425Serve | v425Nearby | 205 | 4/15 | [-9.71, -1.34] | -3.5 |
| all | 1800 | centered425Serve | v500Nearby | 205 | 3/8 | [-5.56, 0.47] | -2.6 |
| all | 1800 | leading425Serve | v500Nearby | 205 | 2/20 | [-13.68, -4.57] | -2.7 |
| standalone | 450 | centered425Serve | leading425Serve | 63 | 2/1 | [-3.28, 7.02] | -2.9 |
| standalone | 450 | centered425Serve | v425Nearby | 63 | 5/6 | [-11.48, 8.34] | -7.8 |
| standalone | 450 | centered425Serve | v500Nearby | 63 | 2/1 | [-3.28, 7.02] | -8.4 |
| standalone | 450 | leading425Serve | v500Nearby | 63 | 0/0 | [0.0, 0.0] | -5.5 |
| standalone | 650 | centered425Serve | leading425Serve | 63 | 3/2 | [-5.0, 8.2] | 0.2 |
| standalone | 650 | centered425Serve | v425Nearby | 63 | 5/6 | [-11.48, 8.34] | -0.1 |
| standalone | 650 | centered425Serve | v500Nearby | 63 | 2/1 | [-3.28, 7.35] | -0.0 |
| standalone | 650 | leading425Serve | v500Nearby | 63 | 2/2 | [-6.25, 6.35] | -0.2 |
| standalone | 900 | centered425Serve | leading425Serve | 63 | 7/1 | [1.64, 18.03] | -1.9 |
| standalone | 900 | centered425Serve | v425Nearby | 63 | 1/5 | [-14.04, 0.0] | -2.3 |
| standalone | 900 | centered425Serve | v500Nearby | 63 | 4/1 | [-1.64, 12.07] | -2.1 |
| standalone | 900 | leading425Serve | v500Nearby | 63 | 1/4 | [-11.48, 1.67] | -0.2 |
| standalone | 1250 | centered425Serve | leading425Serve | 63 | 6/2 | [-1.67, 14.76] | 0.8 |
| standalone | 1250 | centered425Serve | v425Nearby | 63 | 2/8 | [-19.3, 0.0] | 4.2 |
| standalone | 1250 | centered425Serve | v500Nearby | 63 | 0/1 | [-5.17, 0.0] | -0.0 |
| standalone | 1250 | leading425Serve | v500Nearby | 63 | 1/6 | [-16.13, 0.0] | -0.9 |
| standalone | 1800 | centered425Serve | leading425Serve | 63 | 7/1 | [1.59, 17.65] | 0.1 |
| standalone | 1800 | centered425Serve | v425Nearby | 63 | 2/4 | [-10.94, 4.23] | 0.2 |
| standalone | 1800 | centered425Serve | v500Nearby | 63 | 0/1 | [-5.17, 0.0] | 0.5 |
| standalone | 1800 | leading425Serve | v500Nearby | 63 | 0/7 | [-18.75, -4.62] | 0.4 |
