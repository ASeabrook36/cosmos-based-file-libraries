# Adding authentic heading paths to identical passage hits

**Printing the actual heading above a hit often made its scope visible. At 900 tokens it recovered zero additional complete published proofs.** That held question by question on four ordinary passage readers, across two mixed libraries and a third collection of government, privacy and agreement files, under both whole-library and supplied-source search. At 160 tokens headings occasionally displaced part of the answer. 

We replayed 136 original questions twice, using the same retrieved 190- or 425-token passages, with and without their originally chosen neighbors. For each opening the four displays were the original excerpt, its deepest heading, its complete source heading path, and physically preceding text priced at the same allowance as the path. Every display had the identical total cap. The previous passage renderings reopened byte-for-byte for all 2,176 baseline conditions. All 8,704 displayed packets, including the baselines, were verified against their original source intervals and authorized document set. These were independent tests of a frozen reader on previously studied collections. [Protocol](../../demo/library_transfer/claim_heading_transfer/protocol.md) · [All comparisons](typed-heading-transfer/summary.json)

| Source task | Mapped questions | 160-token result, original → full path, by passage policy | 900-token result, original = full path, by passage policy |
|---|---:|---|---|
| Whole mixed libraries A and B | 83 / 96 | 7→7, 7→7, 7→7, 7→7 | 26, 27, 28, 28 |
| Mixed libraries, original source scope | 83 / 96 | 7→7, 7→7, 6→5, 6→5 | 33, 38, 38, 39 |
| Whole privacy, government and NDA library | 30 / 40 | 7→6, 6→5, 4→4, 4→4 | 12, 11, 12, 10 |
| Same public questions, named original file | 30 / 40 | 9→8, 9→8, 5→5, 5→5 | 19, 20, 18, 19 |

The four numbers in each row are flat 190, nearby 190, flat 425, and nearby 425. At 900, deepest-only and equal-price physical prefixes also returned the exact same correct/incorrect source outcome on every individual question as the original displays. At 160, preceding physical text gained one mixed whole-library opening on both long-window policies. Both short-window policies lost the same public mortgage case with any of the three prefixes. The public cases and mixed tasks have different original search scopes and evidence keys. Fiction had no publisher coordinates on 12 cases, one further mixed case lacked a usable annotation and ten public cases had incomplete source mappings.

## When the heading mattered

On whole-mixed flat 190 at 900 tokens, 54/96 queries exposed source heading characters that had been absent, and 31/96 full paths yielded a different rendered packet than the deepest heading. Across those 96 only one query gained characters of a heading intersecting any annotated source interval. A secondary measure asked whether the packet included the complete published evidence **and** every native heading governing the start of each cited span. The ordinary display passed on 21/83, the deepest heading on 23, the whole path on 26 and preceding text on 21. The primary body-evidence score stayed 26/83 throughout. The secondary condition is defined from source structure itself and cannot establish that someone needed the heading to answer.

- **Eligibility scope added.** A public question asked whether someone can qualify for more than one VA education benefit. The named-file 900-token path displayed the source’s “Montgomery GI Bill Active Duty (MGIB-AD)” and its relevant eligibility categories. It recovered the governing path for the already-visible published evidence. The original and extended openings both contained the complete annotated answer. Original agency source
- **Date scope added.** One original table labeled its results “2016 Schedule and results.” Adding that printed heading gave the agent the season of the table. The question also asked for a winner’s birthday using an event founded in 1988 and played through 1992. The date label did not provide the additional linked evidence. Original table receipt and source snapshot
- **The prefix sometimes governs only the start of a passage.** One VA question asked about filing by mail for a daughter. A long passage started inside the section about a *dependent parent*, crossed two actual headings, and then reached the relevant filing guidance. The source-valid prefix described the earlier section and used enough of the 160-token allowance to cut off the original online-filing guidance. The public mortgage case similarly displaced the statement that the next steps depend on the type of loan and on the lender. In whole-mixed flat 190 at 900, 18/34 first passages that acquired a heading prefix also crossed a newly encountered heading that remained visible. In the named public files this happened on 8/11. Verified crossing audit · Original mortgage document

## Availability and cost

| Collection | Documents | Documents with a verified heading | With a nested path | Verified headings | Compressed map of offsets | Map-build time |
|---|---:|---:|---:|---:|---:|---:|
| Mixed A | 823 | 44 | 14 | 366 | 10.8 KiB | 0.92 s |
| Mixed B | 947 | 43 | 14 | 287 | 11.1 KiB | 0.47 s |
| Public40 | 40 | 16 | 12 | 150 | 1.7 KiB | <0.01 s |

Most mixed-library entries are linked article excerpts whose source already supplied a title and prose but no heading hierarchy. The public policies and agreements also lacked usable native heading metadata in the available text. The importer used actual agency and paper headings and printed table section names. It excluded title-only pseudo-paths and the “Abstract” label inserted by a previous projection. Genuine unit labels inside table cells and clauses inside unmarked contract prose were outside the tested heading operation.

Map-build timings start with the existing verified text projections and include reacquiring the four original Natural Questions HTML structures. Additional embeddings and live model calls were zero. The full-path repackaging took 0.40 ms median on whole-mixed flat 190 at 900 tokens, 0.03–0.06 ms on the three other whole-mixed bases, and 0.02 ms on named-public flat 190. Local timings share a token-count cache and concurrent host load. The whole-mixed flat-190 path still sent an average of 900 rendered tokens. Adding a heading consumed part of the same allowance. No model-answer or end-to-end agent latency improvement was measured.

The evidence supports retaining inexpensive native heading coordinates and exposing them when the reader needs the scope of a particular source span. These results give no accuracy case for always using the beginning-of-passage section as a label above an entire arbitrary window. [Source adapter and deterministic renderer](../../demo/library_transfer/claim_heading_transfer/run.py) · [Preceding typed-unit transfer](typed-claim-transfer.md)
