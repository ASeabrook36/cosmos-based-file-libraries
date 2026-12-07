# Do other fields from the same table row improve evidence recovery?

Both methods started with the original governing reader’s exact selected units and ranks. We reproduced all 480 original packet hashes and source ranges before evaluation. The test independently verified original character ranges and complete rendered text across 3,840 packets. The two new methods used the same additional seed tokens on every case. After those seeds, both filled the remaining allowance by the original ordinary passage rule.

## 160 source tokens

| Panel / cohort | Claims | Triggered | governing | rowIdentity | rowDisplaced | physical | flat190 | near190 | flat425 | near425 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| both / natural | 192 | 19 | 70 / 69 | 72 / 71 | 70 / 69 | 73 / 58 | 68 / 60 | 68 / 60 | 55 / 53 | 55 / 53 |
| both / list | 24 | 3 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 2 | 2 / 2 | 2 / 2 | 1 / 1 | 1 / 1 |
| both / sentences | 24 | 1 | 13 / 13 | 13 / 13 | 13 / 13 | 13 / 9 | 11 / 10 | 11 / 10 | 3 / 3 | 3 / 3 |
| both / natural and triggered | 19 | 19 | 4 / 4 | 6 / 6 | 4 / 4 | 5 / 3 | 5 / 3 | 5 / 3 | 2 / 1 | 2 / 1 |
| A / natural | 96 | 12 | 30 / 29 | 30 / 29 | 30 / 29 | 30 / 23 | 30 / 28 | 30 / 28 | 26 / 25 | 26 / 25 |
| A / list | 12 | 2 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| A / sentences | 12 | 0 | 7 / 7 | 7 / 7 | 7 / 7 | 7 / 5 | 5 / 4 | 5 / 4 | 0 / 0 | 0 / 0 |
| A / natural and triggered | 12 | 12 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 3 | 3 / 3 | 1 / 1 | 1 / 1 |
| B / natural | 96 | 7 | 40 / 40 | 42 / 42 | 40 / 40 | 43 / 35 | 38 / 32 | 38 / 32 | 29 / 28 | 29 / 28 |
| B / list | 12 | 1 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 2 / 2 | 1 / 1 | 1 / 1 |
| B / sentences | 12 | 1 | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 4 | 6 / 6 | 6 / 6 | 3 / 3 | 3 / 3 |
| B / natural and triggered | 7 | 7 | 1 / 1 | 3 / 3 | 1 / 1 | 2 / 0 | 2 / 0 | 2 / 0 | 1 / 0 | 1 / 0 |

Each entry shows complete original content, then content with every declared context element. The natural cohort was selected independently of evidence type. The other cohorts were deliberately enriched.

| Reader | Mean visible tokens | Median lookup ms | Mean content fraction | Mean content and context fraction |
| --- | --- | --- | --- | --- |
| governing | 159.94 | 12.52 | 0.5604 | 0.6908 |
| rowIdentity | 159.94 | 9.09 | 0.5664 | 0.6952 |
| rowDisplaced | 159.94 | 9.09 | 0.5636 | 0.6939 |
| physical | 159.93 | 11.84 | 0.5712 | 0.6172 |
| flat190 | 159.98 | 6.51 | 0.5056 | 0.6051 |
| near190 | 159.98 | 6.4 | 0.5056 | 0.6042 |
| flat425 | 160 | 5.14 | 0.4058 | 0.5305 |
| near425 | 159.99 | 5.14 | 0.4058 | 0.5296 |

| Original row versus | Endpoint | Gains | Losses | Difference, pp | 95% source interval, pp |
| --- | --- | --- | --- | --- | --- |
| governing | contentComplete | 2 | 0 | 1.04 | [0.0, 2.6] |
| governing | withContextComplete | 2 | 0 | 1.04 | [0.0, 2.6] |
| rowDisplaced | contentComplete | 2 | 0 | 1.04 | [0.0, 2.6] |
| rowDisplaced | withContextComplete | 2 | 0 | 1.04 | [0.0, 2.6] |
| flat425 | contentComplete | 33 | 16 | 8.85 | [2.08, 16.15] |
| flat425 | withContextComplete | 35 | 17 | 9.38 | [1.56, 16.67] |
| near425 | contentComplete | 33 | 16 | 8.85 | [2.08, 16.15] |
| near425 | withContextComplete | 35 | 17 | 9.38 | [1.56, 16.67] |

Across the natural cohort the extension added 0.99 source tokens per request before ordinary fill. Median computation for rendering and filling both matched packets was 0.12 ms. Identical paired rendering time is conservatively charged to both new arms. Original seed dispositions were {'no eligible exact-price donor': 181, 'not an ordinary table cell': 296, 'matched': 27}.

## 900 source tokens

| Panel / cohort | Claims | Triggered | governing | rowIdentity | rowDisplaced | physical | flat190 | near190 | flat425 | near425 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| both / natural | 192 | 23 | 163 / 161 | 163 / 161 | 163 / 161 | 163 / 153 | 164 / 154 | 159 / 151 | 152 / 146 | 158 / 152 |
| both / list | 24 | 3 | 15 / 15 | 15 / 15 | 15 / 15 | 15 / 11 | 16 / 12 | 13 / 10 | 12 / 11 | 9 / 8 |
| both / sentences | 24 | 1 | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 |
| both / natural and triggered | 23 | 23 | 18 / 17 | 18 / 17 | 18 / 17 | 18 / 15 | 18 / 15 | 18 / 14 | 15 / 14 | 15 / 13 |
| A / natural | 96 | 14 | 80 / 80 | 80 / 80 | 80 / 80 | 80 / 78 | 80 / 78 | 80 / 78 | 77 / 74 | 80 / 77 |
| A / list | 12 | 2 | 9 / 9 | 9 / 9 | 9 / 9 | 9 / 7 | 10 / 8 | 9 / 7 | 8 / 7 | 6 / 5 |
| A / sentences | 12 | 0 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 |
| A / natural and triggered | 14 | 14 | 11 / 11 | 11 / 11 | 11 / 11 | 11 / 11 | 11 / 11 | 11 / 11 | 11 / 11 | 10 / 10 |
| B / natural | 96 | 9 | 83 / 81 | 83 / 81 | 83 / 81 | 83 / 75 | 84 / 76 | 79 / 73 | 75 / 72 | 78 / 75 |
| B / list | 12 | 1 | 6 / 6 | 6 / 6 | 6 / 6 | 6 / 4 | 6 / 4 | 4 / 3 | 4 / 4 | 3 / 3 |
| B / sentences | 12 | 1 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 |
| B / natural and triggered | 9 | 9 | 7 / 6 | 7 / 6 | 7 / 6 | 7 / 4 | 7 / 4 | 7 / 3 | 4 / 3 | 5 / 3 |

Each entry shows complete original content, then content with every declared context element. The natural cohort was selected independently of evidence type. The other cohorts were deliberately enriched.

| Reader | Mean visible tokens | Median lookup ms | Mean content fraction | Mean content and context fraction |
| --- | --- | --- | --- | --- |
| governing | 899.88 | 12.9 | 0.9204 | 0.9374 |
| rowIdentity | 899.88 | 9.28 | 0.9204 | 0.9374 |
| rowDisplaced | 899.88 | 9.28 | 0.9204 | 0.9374 |
| physical | 899.91 | 13.35 | 0.9204 | 0.9268 |
| flat190 | 899.88 | 8.17 | 0.9205 | 0.9281 |
| near190 | 899.86 | 8.22 | 0.9041 | 0.9201 |
| flat425 | 899.93 | 6.78 | 0.8904 | 0.9021 |
| near425 | 899.92 | 6.26 | 0.9215 | 0.9202 |

| Original row versus | Endpoint | Gains | Losses | Difference, pp | 95% source interval, pp |
| --- | --- | --- | --- | --- | --- |
| governing | contentComplete | 0 | 0 | 0.0 | [0.0, 0.0] |
| governing | withContextComplete | 0 | 0 | 0.0 | [0.0, 0.0] |
| rowDisplaced | contentComplete | 0 | 0 | 0.0 | [0.0, 0.0] |
| rowDisplaced | withContextComplete | 0 | 0 | 0.0 | [0.0, 0.0] |
| flat425 | contentComplete | 14 | 3 | 5.73 | [1.56, 9.9] |
| flat425 | withContextComplete | 16 | 1 | 7.81 | [3.65, 11.98] |
| near425 | contentComplete | 12 | 7 | 2.6 | [-2.08, 6.77] |
| near425 | withContextComplete | 15 | 6 | 4.69 | [0.0, 9.38] |

Across the natural cohort the extension added 1.19 source tokens per request before ordinary fill. Median computation for rendering and filling both matched packets was 0.13 ms. Identical paired rendering time is conservatively charged to both new arms. Original seed dispositions were {'no eligible exact-price donor': 193, 'not an ordinary table cell': 352, 'matched': 31}.

Equivalent evidence outside a published alternative is unscored. Original keys do not systematically require companion values such as a candidate name or show title. The study has no answer-model outcomes.

## What changed in the two recovered cases

Both improvements came from newly attached cells that were part of the publisher’s evidence. In the Southwest Finland article, the governing hit already showed the number 2,746. The same-row method attached Sweden, and also attached Soviet Union to the result 5,801. The exact-size displaced control showed Germany and Yugoslavia from other rows. No additional claim became fully supported at the 900-token allowance.

The second case involved Larry Nelson’s playoff history. The selected result said that Dickson won with a birdie on the first extra hole. The same-row method supplied 1998 and the opponent names Jim Colbert and Bob Dickson, with the original Year and Opponent(s) headers. The displaced control retrieved 2000 and Tom Kite and Tom Watson from another playoff. The extra fields helped recover the evidence needed to refute the written claim. Both examples are from panel B at 160 tokens.
