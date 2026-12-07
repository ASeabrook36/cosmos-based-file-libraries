# Typed evidence units across mixed libraries

Adding each unit’s governing heading, row identity or column header gave two additional complete openings at 160 tokens in whole-library search. At 900 tokens the strongest ordinary passage control retrieved two more complete proofs than the typed reader. The strongest gain from the earlier claim-verification task did not carry over to these collections. A complete opening contains the publisher’s evidence for every fact, verified at its original character offsets. These results measure source retrieval before an answering model reads it.

| Question scope | Token allowance | Flat 190 | Near 190 | Flat 425 | Near 425 | Unit body only | Governing context | Physical surroundings |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Whole mixed libraries, 83 mapped / 96 questions | 160 | 7 | 7 | 7 | 7 | 8 | **9** | 8 |
| Whole mixed libraries | 900 | 26 | 27 | **28** | **28** | 27 | 26 | 26 |
| Within original mixed source scope | 160 | 7 | 7 | 6 | 6 | **9** | **9** | **9** |
| Within original mixed source scope | 900 | 33 | 38 | 38 | **39** | 33 | 34 | 34 |
| Whole public 40-file library, 30 mapped / 40 questions | 160 | **7** | 6 | 4 | 4 | 6 | 6 | 6 |
| Whole public 40-file library | 900 | 12 | 11 | 12 | 10 | **13** | **13** | **13** |
| Named original public file | 160 | 9 | 9 | 5 | 5 | **10** | 9 | 9 |
| Named original public file | 900 | 19 | **20** | 18 | 19 | 19 | 19 | 19 |

A/B contain 823 and 947 library entries, 49 and 47 original questions, and 42 and 41 traceable source keys. At 900 tokens the typed reader recovered 14 and 12 complete proofs respectively. Across the two libraries its openings differed from the flat 190-token packets on all 83 traceable questions, yet both readers succeeded and failed on exactly the same questions. Against the 425-token neighbor control it gained five and lost seven, a difference of −2.4 percentage points with a source-cluster bootstrap interval of −10.8 to +6.0 points. At 160 tokens it gained two and lost zero against flat 190. One of those two gains also occurred with a body-only unit. The difference against long-window neighbors was four gains and two losses, with an interval of −3.6 to +8.4 points. These are exploratory transfer estimates on previously studied collections.

**Where it worked.** At 160 tokens all three forms of the typed units collected the full finance evidence on 3/12 questions versus 1/12 for all four ordinary passage readers. All 12 finance keys referred to evidence outside a verified table cell. This transfer gives no basis for assigning those gains to row or column labels. At 900 tokens, nearby 425-token passages reached 10/12 versus 8/12 for governing context. On government prose all seven methods covered 10/12. On research papers governing context covered 1/16 in full-library search and 1/16 inside the supplied paper, versus 3/16 for flat 425 over the library and 6/16 for near 425 inside the paper.

**Multiple sources.** Thirty-two questions required at least two different source documents under every released proof alternative. Each of the seven readers covered 0/32 at 160 and 4/32 at 900 in whole-library search. Inside the original table and its linked destination set, governing context covered 6/32 versus 8/32 for near 190. The frozen reader adds context from within the selected file. Its index has no cross-file traversal.

**Named public files.** In the publisher’s named-file task the 900-token governing result comprised 12/13 government, 4/12 privacy and 3/5 NDA cases with mapped references. Body-only and physical-surroundings units matched the governing reader on every case. Opening less than an entire released passage can still give an agent enough information to answer it. Twelve fiction questions had no published character-level key, one mixed question had no usable annotation, and ten public questions lacked a fully mappable source key. All 136 cases remain in the operational denominators.

## What it costs

The unchanged reader ranks ordinary passages using local MiniLM and SQLite full-text search. It finds up to 256 lexical unit candidates, intersects them with the 24 best ordinary passage anchors, reserves at most half the evidence budget for up to three units, then fills the balance with ordinary hits. At 900 tokens, median mixed-library eligible candidates were 110 with context and 102.5 with body-only. All 96 governing openings contained three seed blocks, averaging 134 tokens. Fifty-nine contained additional source context in at least one seed. The average final opening contained 899.8 tokens.

| Local installation | Governing units | Original native table rows | Additional governing postings | Compressed map of original coordinates | Index build for all controls and candidate | Source projection |
|---|---:|---:|---:|---:|---:|---:|
| Mixed A | 18,979 | 489 | 1.62 MiB | 240 KiB | 64.5 s | 0.99 s |
| Mixed B | 14,700 | 524 | 1.21 MiB | 182 KiB | 52.4 s | 1.75 s |
| Public40 | 3,334 | 0 | 0.40 MiB | 39 KiB | 27.1 s | 0.04 s |

Over the mixed libraries, median query time including the common query encoder was 6.7 ms for the governing reader at 160 tokens and 5.9 ms at 900. Ordinary passage/neighbor medians ranged from 3.3 to 3.7 ms at 160 and 4.2 to 5.5 ms at 900. The benchmark alternated method order and shared cached token counts on a concurrently loaded host. These are local measurements. The governing reader needs the 190-token passage index plus its own lexical postings and source map, with zero additional embeddings. Installation figures above cover the entire experimental comparison. All 3,808 receipts reopened exact source bytes and obeyed their original grant and token cap.

Native paper and agency headings, basic table rows and cells, source captions, lists and sentence spans were indexed in original coordinates. Financial publisher grids supplied a physical first row without explicit header roles. Nested natural-question tables in four documents fell back to their source prose to avoid inventing row relationships. The public 40-file library supplied agency headings and lists but included no rendered table rows. Its 16 privacy policies and eight contracts used their original prose text. Long published evidence can exceed a short opening, and the source coverage metric gives headings independent credit only where the publisher actually annotated them.

[Complete paired results and source-cluster intervals](typed-claim-transfer/summary.json) · [Ingestion and retrieval protocol](../../demo/library_transfer/claim_transfer/protocol.md) · Immutable implementation and input manifest
