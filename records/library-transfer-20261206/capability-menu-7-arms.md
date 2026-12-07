# Do agents use reading tools that fit the source?

Both models answered the same 24 original questions over 24 fresh files and 78,833 words. The sources were eight company filing pages containing both original tables and prose, eight scientific papers with published section names, and eight works of fiction. Four independently identifiable story questions searched the whole library. The other 20 kept the active document supplied by their benchmark.

All tool menus begin with identical verbatim hits. The same read operation can open nearby text, the current source section, or a verified table row and its headers. Every request, including an unavailable action, uses one of two attempts. A read costs up to 480 tokens, with 1,200 allowed including the opening. The verified menu advertises only supported actions for the specific hit, with exact source prices.

| Interface | Fully supported Luna / Sol | Correct Luna / Sol | Mean evidence tokens Luna / Sol | Mean menu tokens | Total time seconds Luna / Sol | Mean input Luna / Sol | Mean output Luna / Sol |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General tool descriptions | 6 / 11 | 9 / 15 | 446.88 / 561.21 | 56 | 23.06 / 24.94 | 36607.8 / 47751.5 | 163.0 / 190.2 |
| Every hit and action | 8 / 11 | 9 / 15 | 526.46 / 585.92 | 127 | 24.04 / 24.72 | 38037.5 / 46594.3 | 147.0 / 185.3 |
| Per-hit actions and price | 8 / 14 | 10 / 17 | 462.46 / 626.88 | 85.46 | 20.38 / 22.99 | 37165.6 / 48323.8 | 144.2 / 189.5 |
| File-wide actions, fixed ceiling | 7 / 12 | 11 / 17 | 469.12 / 571.67 | 98.12 | 23.24 / 22.69 | 37231.6 / 46415.7 | 142.5 / 190 |
| Per-hit actions, fixed ceiling | 9 / 13 | 14 / 17 | 493.75 / 560.5 | 94.04 | 15.5 / 19.66 | 37814.5 / 47031.6 | 159.5 / 180.9 |
| Single return, ordinary passages | 10 / 19 | 14 / 19 | 1112.96 / 1112.96 | 0 | 17.7 / 19.67 | 12488.6 / 14538.6 | 102.8 / 136.1 |
| Single return, passages and neighbors | 12 / 19 | 14 / 19 | 1111.25 / 1111.25 | 0 | 18.61 / 19.2 | 12486.5 / 14536.5 | 120.7 / 129.2 |

## What the models chose

| Menu | Nearby / section / table opens | Failed attempts | Sessions stopping at opening | Sessions ignoring available table read | Sessions ignoring available section read |
| --- | ---: | ---: | ---: | ---: | ---: |
| General tool descriptions | 37 / 9 / 8 | 7 | 4 | 4 | 7 |
| Every hit and action | 43 / 8 / 7 | 3 | 3 | 5 | 9 |
| Per-hit actions and price | 44 / 7 / 7 | 3 | 2 | 5 | 9 |
| File-wide actions, fixed ceiling | 41 / 7 / 7 | 5 | 4 | 5 | 9 |
| Per-hit actions, fixed ceiling | 40 / 8 / 10 | 3 | 3 | 2 | 8 |

## Paired changes in full support

| Candidate | Comparison | Wins / losses | Change in points | 95% interval across original files |
| --- | --- | ---: | ---: | ---: |
| Per-hit actions and price | General tool descriptions | 5 / 0 | +10.42 | +2.08 to +20.83 |
| Per-hit actions and price | Every hit and action | 4 / 1 | +6.25 | -2.08 to +14.58 |
| Per-hit actions and price | File-wide actions, fixed ceiling | 5 / 2 | +6.25 | -4.17 to +16.67 |
| Per-hit actions and price | Per-hit actions, fixed ceiling | 4 / 4 | +0.00 | -10.42 to +10.42 |
| Per-hit actions and price | Single return, ordinary passages | 4 / 11 | -14.58 | -31.25 to +0.00 |
| Per-hit actions and price | Single return, passages and neighbors | 3 / 12 | -18.75 | -33.33 to -6.20 |
| Per-hit actions, fixed ceiling | File-wide actions, fixed ceiling | 5 / 2 | +6.25 | -4.17 to +18.75 |

The capability map took 0.004 seconds to create from all original projected files locally. Native timing includes tool handling, model execution, shared-host scheduling and initial lookup. The machine measured the combined time to pack both ordinary packets, which conservatively overstates the individual ordinary retrieval time. A successful answer required both factual correctness and visible citation support under two independent blind reviews with adjudication.

[Recorded sources, errors, supported answers and provider usage](capability-menu-independent/results-7-arms.json) · Frozen source and tool presentations · Originals and independent source selection
