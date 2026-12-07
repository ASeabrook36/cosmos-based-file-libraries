# Restricting the model to available actions

Every cell uses the same original questions and models. ‘Gained’ and ‘lost’ count individual answers that changed full-support status when the decoder restricted the available choices.

| Group | Menu | Valid original → bound | Supported original → bound | Gained | Lost | Total tokens original → bound¹ | Seconds original → bound¹ |
|---|---|---:|---:|---:|---:|---:|---:|
| all | read | 74 → 89 / 90 | 11 → 12 / 90 | 1 | 0 | 1770 → 1646 | 9.5 → 9.3 |
| all | source | 47 → 74 / 90 | 9 → 9 / 90 | 0 | 0 | 2078 → 1876 | 13.9 → 13.5 |
| panel/logistics_manager | read | 27 → 30 / 30 | 8 → 9 / 30 | 1 | 0 | 1677 → 1639 | 7.8 → 8.1 |
| panel/logistics_manager | source | 18 → 27 / 30 | 7 → 7 / 30 | 0 | 0 | 1993 → 1855 | 12.0 → 12.3 |
| panel/operations_manager | read | 27 → 29 / 30 | 1 → 1 / 30 | 0 | 0 | 1688 → 1661 | 10.9 → 10.7 |
| panel/operations_manager | source | 21 → 25 / 30 | 1 → 1 / 30 | 0 | 0 | 2161 → 2136 | 14.6 → 14.5 |
| panel/researcher | read | 20 → 30 / 30 | 2 → 2 / 30 | 0 | 0 | 1944 → 1638 | 9.9 → 9.0 |
| panel/researcher | source | 8 → 22 / 30 | 1 → 1 / 30 | 0 | 0 | 2080 → 1637 | 15.2 → 13.8 |
| tier/large | read | 44 → 44 / 45 | 10 → 10 / 45 | 0 | 0 | 2131 → 2131 | 15.4 → 15.7 |
| tier/large | source | 29 → 31 / 45 | 8 → 8 / 45 | 0 | 0 | 2136 → 2140 | 21.3 → 21.8 |
| tier/small | read | 30 → 45 / 45 | 1 → 2 / 45 | 1 | 0 | 1409 → 1161 | 3.7 → 2.8 |
| tier/small | source | 18 → 43 / 45 | 1 → 1 / 45 | 0 | 0 | 2020 → 1612 | 6.5 → 5.2 |

¹ Arithmetic means across native trajectories, including action selection. The JSON includes medians, paired source-scenario intervals, effects within each menu, changes in the difference between menus, and every switched question. This diagnostic was proposed after invalid actions appeared in the historical pilot.

[Paired effects and individual gains and losses](paired-effect.json)
