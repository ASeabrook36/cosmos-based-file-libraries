# What a file library should return when someone cites a table

**Opening the cited row together with its governing headers made 35 more of 144 recorded answers verifiable.** The agent received the same search results and wrote the same words. The improvement came from what the reader could open afterward. It required zero additional answering-model calls and zero additional model tokens. [Try the original Excel answer](assets/office-table-citation.html) · [Try the two-city rainfall answer](assets/table-citation-demo.html)

In the Excel example, an agent correctly answered that South Dakota ranked **29th** for one-year numeric population change and **21st** for cumulative numeric change. Its citation pointed to row 52. That row contains 19 cells, including several other ranks. The new opening shows P52 and R52 beneath their respective merged headings for period and measure. A reader can now check which number belongs to which claim using the actual workbook. [Original Office files and provenance](../demo/table_citation_lab/native/SOURCES.md)

## What changes in the library

At ingestion, keep a verified relationship from each eligible data row to the original header or header cells that define it. Preserve the library, document, revision and physical coordinates. For a normal text search, the model can still receive the same passages and line numbers. When it cites a line, the answer client checks the evidence that was actually delivered in that session. If the cited span consists of data rows in one verified table and the governing headers were visible, the saved citation opens both. Native Excel and Word openings also verify the original Office bytes. Ambiguous layouts, unseen headers and references outside the known source receive no extra support. [Local answer client and replay instructions](../demo/table_citation_lab/README.md)

This gives the study a change to make alongside the library-style passage search. The passage remains a discovery unit. Its **source address** can lead to the precise evidence a reader needs to verify a claim. The same relationship can also be offered to the agent as a short citation like `[R7]`, or used in an exact row lookup. None of these operations requires a separate embedding for every row. The local tests used the existing structure-aware search as the baseline. They did not measure a deployed the library service or Cosmos latency. [Project retrieval foundations](consults/2026-11-01-retrieval-foundations-roadmap.md)

## The same answers, opened two ways

Each of 72 questions was answered by GPT-6-Luna and GPT-6.2-Sol. We graded both presentations of each answer. The independent source audit also checked whether the cited locations contained the original rows, headers and other evidence specified in the answer key.

| Question set | Distinct questions | Answers with all specified evidence before → after | Gains / losses |
|---|---:|---:|---:|
| CUPS print-media sizes and JPL planetary data | 16 | 22/32 → 32/32 | 10 / 0 |
| NOAA climate normals and Palmer penguin observations | 20 | 26/40 → 32/40 | 6 / 0 |
| Original GSA Word and readxl/Census Excel tables | 16 | 23/32 → 29/32 | 6 / 0 |
| Gapminder historical data and EPA vehicle fuel economy | 20 | 21/40 → 34/40 | 13 / 0 |
| **Total** | **72** | **92/144 → 127/144** | **35 / 0** |

Independent blind model reviewers scored full answer support at **92/144 → 128/144**. One of their 36 gains came from a disagreement about the same Ghana answer. Its original citation already included the header and every observation from 1952 through 2007. Both openings therefore supported its explanation that there was no 2003 observation. Crediting that equivalent proof on both sides gives **93/144 → 128/144**, also a gain of 35. The final, larger holdout contained 1,938 data rows from two public data files, projected into 20 Markdown documents; it replicated the effect with 13 gains. These are selected table questions, two answers per question and one recorded trajectory per condition. The percentages describe this benchmark. [Blinded paired results](../records/table-citation-lab-20261206/passive-outcomes.json) · Source and grader cross-check · [Larger holdout provenance](../demo/table_citation_lab/autolink/fixture/sources.md)

An opening can supply a column’s meaning, but the selected row still has to be right. One answer gave Boston’s correct July temperature and cited June. It stayed unsupported. Another answer cited a range beginning at the Markdown separator; the conservative reader left that reference alone. Questions about a dataset’s completeness can also require a coverage statement or a complete set of rows. Question-level evidence audit

The application still does local work. On three recorded answers, a warmed client took a median **0.009–0.142 ms** to open the evidence and **0.015–0.018 ms** to bind the answer. Constructing the verified Office client took **113 ms** versus **15 ms** for the ordinary client on the three-file corpus. Those are seven local construction samples and 101 repeated binds and opens per example. Source import, network access and UI rendering were outside these measurements. The public client also rejects partial coordinates and ambiguous filename fragments; replaying every search across the 144 answers preserved all 68 originally offered answer links and separately resolved one additional same-document range. The scores above use the frozen links. [Timing data](../records/table-citation-lab-20261206/client-timing.json) · Public client replay

## What happens when the agent sees structure during search

The NOAA/Palmer comparison used 452 original data rows across 18 files. Each agent received the same initial underlying sources and could search up to twice more. A separate experiment added exact filtering by field and value. Each cell below gives **fully supported answers out of 20 / total model turns / median elapsed seconds per question**.

| What the model received | GPT-6-Luna | GPT-6.2-Sol |
|---|---:|---:|
| Current passages with ordinary lines | 10 / 20 / 4.62 s | 16 / 27 / 5.24 s |
| Same reader with long row-and-header IDs | 14 / 22 / 4.93 s | 20 / 26 / 5.24 s |
| Same reader with short row-and-header IDs | 15 / 23 / 4.90 s | 19 / 26 / 4.83 s |
| Short IDs and optional exact row lookup | 16 / 23 / 4.56 s | 20 / 25 / 4.95 s |

Across the identical 20 opening searches, the source displays consumed 29,600 tokens with ordinary lines, 35,806 with long IDs and 31,622 with short IDs. Short labels removed **67% of the extra display tokens** charged by long IDs. End-to-end provider tokens include the model’s instructions, output and any repeated history. Short IDs used **319,891 vs 257,183** tokens for Luna and **403,807 vs 418,386** for Sol relative to ordinary lines. The models chose different numbers of follow-up calls. Concurrent sampling, small case counts and model variability leave no general end-to-end speed or token winner for active labels. [Per-model costs, grades and paired changes](../records/table-citation-lab-20261206/summary.json)

The initial search omitted at least one specified piece of evidence on five questions. Sol chose exact lookup four times and recovered five missing facts directly, finishing with all evidence on 20/20 questions versus 19/20 with ordinary follow-ups and short labels. Luna never invoked exact lookup. On the larger holdout, an automatic field/value rule contributed **zero new rows** across all 95 observed searches. All 20 opening prompts were identical between compared arms. The matched reruns still produced slightly different grades. That is a reason to require evidence that the mechanism actually fired before attributing a gain to it. [Lookup traces and results](../demo/table_citation_lab/recovery/results.md) · [Automatic retrieval comparison](../demo/table_citation_lab/autolink/results.md)

## Native files and storage

On 16 original Office questions, both models gave 15/16 factually correct answers with both readers. Showing short row citations improved fully supported answers from **11 to 15** for Luna and **12 to 15** for Sol, adding 174 source-display tokens per question on average. A new 12-question panel tested a four-label cap. It cut mean input presentation by 111 tokens but reduced fully supported answers from 11 to 10 for Luna and from 12 to 10 for Sol. When a user needs to verify a comparison, the other alternatives can be part of the proof. [Office methods, measurements and physical-coordinate examples](../demo/table_citation_lab/native/README.md)

We also tested one citation for an entire comparison. The service verified complete membership against the original table before issuing the citation. Both agents already saw all the same rows and their individual citations. Among nine eligible questions, Sol used the set citation six times and fully supported answers moved from 5/9 to 6/9. Luna never used it and its repeat answers moved from 3/9 to 2/9. Both were factually correct on all nine with either option. The other three questions triggered the intended refusal for a partial, oversized or single-row set. Group openings can prove a maximum across alternatives; this small pilot does not justify making them the default. [Complete-set comparison and replay](../demo/table_citation_lab/native/groups/README.md)

Unfamiliar files can expose intake limits before an agent ever searches. An optional reader recovered a genuine UCI Energy Efficiency workbook after verifying two physically empty worksheets. All **7,680** data cells and their header bindings were independently checked against the untouched workbook XML, including the stored numeric spellings. A second workbook with a drawing relationship remained unsupported. This is a standalone intake qualification. [Original-file audit and reproducible example](../demo/table_citation_lab/intake/README.md)

The local archive separates the answer's short references, the exact source rows, the retained revision and the common table header. It demonstrates reopening after an edit and denying access after revocation. For 20 actual saved answers, sharing headers used **51,821 vs 57,886 serialized bytes**, 10.5% less than copying the header into each cited row. An alias opening took four local keyed reads with shared headers and three with inline headers. Saving only one row per header made sharing larger. The 10,000-row synthetic workload saved 30.5%. This gives a concrete point-read design and a measurable tradeoff to take to Cosmos. Request units, network time, production permissions and deployment cost remain unmeasured. [Archive implementation, commands and measurements](../demo/table_citation_lab/storage/README.md)

The archive also accepts an **ordinary Markdown line citation** from the answer client. A saved two-row Subaru reference can still reopen both configurations and their shared header after the source changes. The host retains the answer wording; the archive stores the validated offsets, digest and original evidence. Revoking the old revision prevents that evidence from reopening. A native Office opening requires access to its pinned original workbook or Word document. [Try the retained ordinary reference](../demo/table_citation_lab/storage/ordinary-lines.md)

## Decision

I would put **ordinary citations that reopen their governing evidence** into the next local file-library build first. They help both model tiers, preserve the answer and add no model traffic. Offer explicit row citations and exact lookup when the agent needs to reason across rows or recover missing data. Keep ordinary line and passage fallback for unfamiliar or ambiguous layouts. Before making a general product claim, repeat the paired opening test on a representative customer library with its own questions, revisions and access rules. That validation can still run locally.

The final local regression suite passed all 2,878 tests. Across the experiments we collected 440 new answer trajectories, comprising 493 answering turns and 319 blind review sessions. The passive comparison also reused 32 earlier CUPS/JPL answers. The public Markdown and Office MCP servers completed an initialization, search, answer binding and reopening over stdio in separate processes. Session inventory · MCP wire replay

All retrieval, source opening and storage measurements ran locally. Answering and blind grading used included Codex subscription quota. No Azure resources were used. The account-wide weekly meter read 8% used at the start and 16% used at the end. It reported a reset on Saturday, December 12 at 1:36 p.m. Eastern. Starting meter · Ending meter
