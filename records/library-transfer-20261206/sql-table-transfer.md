# When an ordinary source packet leaves out database rows

On 25 human questions about 17 distinct tables above the 5,000-token allowance, an independently supplied calculation returned the published SQLite value with complete original-row evidence on 23. Hybrid passage and neighboring text reached 3 at both 900 and 5,000 tokens. Giving that reader the exact columns needed by the published calculation raised it to 6 at 900 and 19 at 5,000. The publisher supplied the column names for that control. A model choosing them can make additional mistakes.

The tests use 101 distinct published human questions, 91 original relational tables and 75 databases. Every condition was told which original table to use. The same public operation ran on either all stored values or only the original cells entirely visible in the returned text. This measures how much evidence a retrieval strategy supplies. The prospective test of model planning and final answers is separate.

| Original table size | Questions | Hybrid + neighbor 900 | Oracle columns 900 | Hybrid + neighbor 5,000 | Oracle columns 5,000 | Complete table operation |
|---|---:|---:|---:|---:|---:|---:|
| Up to 900 | 48 | 48 | 48 | 48 | 48 | 48 |
| 901–5,000 | 28 | 11 | 27 | 28 | 28 | 28 |
| Above 5,000 | 25 | 3 | 6 | 3 | 19 | 23 |

All ordinary readers received the exact source row count. They earn full credit for unfiltered counts directly from that value. When a whole original table fit, the reader received it in physical order. The score requires the independent answer and complete evidence for the calculation. A numerical match on partial evidence is reported separately in the underlying records.
## Where the 25 large questions came from
The 24 train/development questions used 16 tables across 11 databases. Complete-table execution verified 22/24, versus 2/24 at ordinary 5,000. The one unique large published-test question was an unconditional count from the affiliation table, which both methods answered. Consequently the published test split cannot independently reproduce the development improvement. Large tables ranged from 5,398 to 121,076 rendered tokens. They included cars, baseball, music sales, university records, hotels, film rentals, world demographics, invoicing, wine, tennis, airline flights and research affiliations.
Yale’s original archive contains 10,181 annotated questions across these splits. Before executing answers, 983 met the registered one-table aggregate grammar and source limits (805 train/development, 178 published test). Only 72 of the 10,181 original questions both qualified and referenced a table above 5,000 tokens under these size limits. Other tasks include joins, grouping, nonaggregates and tables beyond 25,000 rows or 160,000 rendered tokens. The 101-case deliberately size-balanced sample should not be read as the prevalence of these tasks in a real file library. [Original Yale Spider release](https://yale-lily.github.io/spider) · [Pinned archive mirror](https://huggingface.co/datasets/HAL-9001/spider-databases/tree/4a01bbac6520cd35b216db9e1724e5e1ada60aa4)
## Concrete successes and failures
A music-store question asked for the average unit price across 3,503 tracks. The 5,000-token packet yielded 0.99 on the visible rows. The verified service returned about 1.050805 across the full table. For a Dutch district’s total population, the ordinary reader happened to find the correct total of 545,548 but could not show that it had seen every matching city. The source-backed operation could.
The two complete-source disagreements were both on a flight table. Its original text stores airport codes with a leading space. The published SQL compares the unpadded strings APG and ATO, returning zero in both cases. The existing typed reader trims spaces and returned 11 and 7 matches. A receipt proves which cells and comparison were used. Semantic rules about literal matching still matter. Both disagreements count as failures against the public reference.
## Local cost
| Larger tables only | Mean returned source tokens | Median local milliseconds | Published value agreement | Completely supported |
|---|---:|---:|---:|---:|
| Ordinary 900 | 900.0 | 9.0 | 8/25 | 3/25 |
| Ordinary 5,000 | 4999.4 | 42.3 | 14/25 | 3/25 |
| Oracle columns 900 | 792.9 | — | 11/25 | 6/25 |
| Oracle columns 5,000 | 2597.7 | — | 21/25 | 19/25 |
| Complete calculation | 92.3 | 4.1 | 23/25 | 23/25 |

Local ingestion and hybrid index construction for the 91 selected tables took 55.8 cumulative seconds and encoded 3,630 previously uncached source windows. The dense arrays occupied 5.3 MiB. These are single-machine measurements. Ordinary query time includes dense query encoding, FTS5/vector ranking and packet preparation where needed. The full calculation time includes exhaustive source receipt replay. Neither includes a model planning or answer call. A calculation returns its compact interpreted result, column names, source row count and an address to the full receipt; pulling the audit back into the model costs extra.
Per-question results · Selection and upstream denominators · Offline verification · [Frozen comparison](../../demo/library_transfer/sql_table_transfer/protocol.md)
