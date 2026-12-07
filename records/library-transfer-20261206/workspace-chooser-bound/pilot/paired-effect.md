# Restricting the model to available actions

Every cell uses the same original questions and models. ‘Gained’ and ‘lost’ count individual answers that changed full-support status when the decoder restricted the available choices.

| Group | Menu | Valid original → bound | Supported original → bound | Gained | Lost | Total tokens original → bound¹ | Seconds original → bound¹ |
|---|---|---:|---:|---:|---:|---:|---:|
| all | read | 20 → 24 / 24 | 4 → 4 / 24 | 0 | 0 | 2142 → 2004 | 18.8 → 11.7 |
| all | source | 15 → 19 / 24 | 2 → 2 / 24 | 0 | 0 | 2196 → 2227 | 22.0 → 16.6 |
| panel/backend_developer | read | 11 → 12 / 12 | 4 → 4 / 12 | 0 | 0 | 2235 → 2144 | 18.4 → 10.7 |
| panel/backend_developer | source | 6 → 8 / 12 | 2 → 2 / 12 | 0 | 0 | 2098 → 2155 | 22.9 → 16.3 |
| panel/product_manager | read | 9 → 12 / 12 | 0 → 0 / 12 | 0 | 0 | 2049 → 1864 | 19.1 → 12.8 |
| panel/product_manager | source | 9 → 11 / 12 | 0 → 0 / 12 | 0 | 0 | 2294 → 2299 | 21.1 → 16.9 |
| tier/large | read | 12 → 12 / 12 | 3 → 3 / 12 | 0 | 0 | 2286 → 2286 | 19.1 → 18.6 |
| tier/large | source | 7 → 8 / 12 | 0 → 0 / 12 | 0 | 0 | 2306 → 2323 | 26.1 → 26.3 |
| tier/small | read | 8 → 12 / 12 | 1 → 1 / 12 | 0 | 0 | 1998 → 1722 | 18.4 → 4.9 |
| tier/small | source | 8 → 11 / 12 | 2 → 2 / 12 | 0 | 0 | 2086 → 2130 | 17.9 → 6.9 |

¹ Arithmetic means across native trajectories, including action selection. The JSON includes medians, paired source-scenario intervals, effects within each menu, changes in the difference between menus, and every switched question. This diagnostic was proposed after invalid actions appeared in the historical pilot.

[Paired effects and individual gains and losses](paired-effect.json)
