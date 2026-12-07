# Structure-aware indexing and presentation on fresh documents

**Follow-up after the Word parser repair.** Both originals now index successfully. All three setups passed 7/9 on the original questions. The replay records when the assistant used nearby passages and when it opened a heading. [Repaired replay and section choices](local-structure-parser-replay-20261203.md)

**Keep the existing index as the default.** It made all three original documents searchable and produced seven fully supported answers on nine fresh questions. The structure-aware index accepted the Markdown proposal and rejected both Word documents. Its two presentations each produced three fully supported answers. All twelve granular attempts on the unavailable Word files told the user the evidence was missing.

On a separately selected Word file that both indexes accepted, opening a heading supplied a missing verification procedure. The answer then matched the quality of the default answer with less source text delivered across the three questions. These results identify a Word compatibility issue and a specific benefit of heading navigation. [Complete scorecard, answers, citations, grades and tool traces](../records/local-structure-comparison-20261203.json)

## Original nine questions

The ordinary and granular compact conditions showed the same fields and offered the same search and source-read tools. The third condition showed the same granular passages with added heading ancestry, section scope and actions to open a section or browse an outline. A strict pass required all prespecified facts, supporting citations to passages actually received, and no materially wrong or unsupported addition.

| Setup | Documents indexed | Fully supported answers | Supported facts | Facts located by source phrases, initial → final | Source tokens delivered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default indexing and compact presentation | 3/3 | 7/9 | 23/26 | 20 → 24 | 26,406 |
| Structure-aware indexing and compact presentation | 1/3 | 3/9 | 8/26 | 8 → 8 | 22,409 |
| Structure-aware indexing with heading navigation | 1/3 | 3/9 | 8/26 | 8 → 8 | 20,275 |

The default published 45 passages from the shore-facilities grant guide, 18 from the T Levels student activity pack and 16 from the Cargo workspaces proposal. The granular worker published 15 passages from Cargo. For the three Cargo questions, all three setups found source phrases for all eight required facts on the first search. Both granular conditions had fewer competing documents in their index.

The two Word failures happened before search. In the shore-facilities document, the Word parser treated a drawing's `a:moveTo` geometry element as an unsupported paragraph change. In the T Levels document, the parser stopped on a `w:sym` symbol inside a table. Small Word examples reproduced both failures. These are the first observed blockers in each original. Retest both originals after repair to find any subsequent blockers.

## Word file accepted by both indexes

After observing the two ingestion failures, we added the first new original Word document to pass prespecified ingestion, length and authored-heading checks. The GSA *Microsoft Word 2013 Detailed Checklist* was the sixth candidate screened. Three new questions were frozen before ranking. Each condition searched a separate four-file library that included the original three files, with the same two refusals in the granular conditions. The default indexed 24 passages from the checklist. The granular version indexed 204 and retained 301 original source units.

| Setup | Fully supported answers | Supported facts | Facts located by source phrases, initial → final | Source tokens delivered |
| --- | ---: | ---: | ---: | ---: |
| Default indexing and compact presentation | 2/3 | 8/9 | 9 → 9 | 3,921 |
| Structure-aware indexing and compact presentation | 1/3 | 7/9 | 6 → 6 | 812 |
| Structure-aware indexing with heading navigation | 2/3 | 8/9 | 6 → 8 | 1,439 |

**The accessible-table question explains the difference.** The initial granular result contained the picture-versus-table test. The navigation assistant opened the heading about creating data tables. That read added 627 source tokens across 26 original rows, including the gridline check for merged or split cells and the Shift+F1 procedure for verifying a header row. Its answer cited the newly delivered rows. Compact granular answered immediately and inferred a diagnostic from instructions for setting the header-row option. The default had the full documented procedure in its opening passage. The other two navigation answers used the starting passages.

## Scoring sensitivity

Two details in the frozen rubric were stricter than the question wording. The default Cargo answer correctly explained joint workspace resolution but did not explicitly rule out concatenating lockfiles. On the contrast question all three setups correctly gave the requested 12-point threshold and both example ratios. The rubric also required saying the threshold covered smaller text. After grading, an independent review checked those nine replies and their actual citations for the Cargo, contrast and table questions.

Accepting the direct answers on just the two wording-sensitive questions gives **8/9, 3/9 and 3/9** on the original nine, and **3/3, 2/3 and 3/3** on the checklist, in table order. The Word ingestion finding and the table-navigation result hold under either reading. Literal phrase coverage is another diagnostic. An equivalent sourced answer can pass even when an exact rubric phrase is absent.

## How the test ran

- An independent author chose the three original public documents and froze nine questions, 26 required facts and their source locations before ranking. The checklist contributed three more questions and nine required facts. Each document had a lookup, a multipart question and a question spanning sections. This was one answer per question and setup.
- The project's normal local worker, tokenizer, publication and source-read API ran against in-memory stores. An Apache-licensed MiniLM encoder generated 384-dimensional vectors on the Mac. Long texts contributed all their tokens using weighted windows. Search used the stored vectors with exact cosine similarity, three hits, immediate neighbors, a 6,000-source-token limit per result and up to three further library calls. Independent recomputation verified all 168 ranked hit IDs. The starting hits, passage text, order and citations matched between both granular presentations on all twelve questions.
- Answerers used ChatGPT-authenticated Codex with the same model, medium reasoning and fresh contexts. Each decision saw only its own question and library conversation. Two independent blinded reviews graded every answer. A further reviewer adjudicated seven cases with differing or inconsistent flags. Each final supported fact was checked for a delivered citation ID. The scorecard retains all 36 answers and the original reviews.
- Incremental Azure spend was **$0**. The 57 answering decisions, 72 blind reviews and seven adjudications used Codex quota, plus one setup check. Source tokens above count the bodies handed to the answerer across reads. Model inputs also include instructions, conversation replay, tool metadata and Codex overhead. Across the three checklist questions, answering consumed 45,171 / 43,460 / 60,718 input tokens in table order. Smaller passages reduced delivered text, while a follow-up model turn increased total input. The run measured local search and Codex answering. Azure ranking, latency and database charges remain unmeasured.
- During verification, six default T Levels passage references exposed a missing-image-byte issue in the primary test harness when opening their source. No primary answerer chose that action. The extension restored the worker's stored image bytes and verified the affected references before answering. A shared local embedding cache makes recorded ingestion times unsuitable for a comparison of cold indexing costs.

The published-data decision is to keep granular ingestion opt-in, repair the two Word parser cases, then replay the original files and questions. The table question is a regression case for preserving and opening the full authored procedure.
