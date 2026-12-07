# What did document structure add on unfamiliar tables and prose?

**The frozen reader transferred one useful behavior to an unfamiliar table family.** It attached the column labels that explain the numbers in a search hit. Both models then gave eight correct table answers with all the required source evidence available, up from three with ordinary search and four with nearby text. Only two of those eight structured answers, on either model, cited everything a reader needed to verify the answer. On prose the additions duplicated information already present in the hits. Full-session token use grew slightly on both models, and speed gains varied.

## What the agents actually answered

Each cell covers ten distinct questions. “Correct” requires the requested facts. “Correct with evidence in hand” also requires delivery of the answer key's original sources. “Fully cited” requires the answer's own references to establish its claims, including any material extra claims. The citation score accepts equivalent original proof, so a self-describing row can count even without the answer key's preferred header. All answering sessions used the same prompt demanding original document and line citations.

| Library and model | Measure | Passages | Equal nearby text | Structure |
|---|---|---:|---:|---:|
| CODATA, Luna | Correct | 7 | 9 | 8 |
| | Correct with evidence in hand | 3 | 4 | 8 |
| | Fully cited | 2 | 3 | 2 |
| CODATA, Sol | Correct | 7 | 8 | 8 |
| | Correct with evidence in hand | 3 | 4 | 8 |
| | Fully cited | 1 | 3 | 2 |
| Homebrew, Luna | Correct | 8 | 8 | 8 |
| | Correct with evidence in hand | 8 | 8 | 8 |
| | Fully cited | 6 | 6 | 6 |
| Homebrew, Sol | Correct | 8 | 8 | 8 |
| | Correct with evidence in hand | 8 | 8 | 8 |
| | Fully cited | 6 | 7 | 6 |

**One answer explains the difference.** Asked which edition gave a larger uncertainty for the gravitational constant, both models correctly said 2010. Every condition had the two rows. Structure also delivered the headings that identified which of two adjacent numbers was the uncertainty. Both structured answers cited the rows, and neither cited the headings. Across this and two other questions with recovered headers, all six structured answers cited every required data row and none cited the headers. Conversely, on a question about correlation, nearby text also reached the header and both models used it to support the absence of a correlation column. One Luna nearby answer gave the correct 2014 elementary charge despite explicitly acknowledging that its packet lacked the 2014 entry. That earns factual credit and no credit for source support. Direct check of six answers against original lines · Luna judgments · Sol judgments

Each answer was graded independently twice by fresh GPT-6.2-Sol sessions with the condition labels, timings and competing answers hidden. A third reviewer settled one disagreement across the two tiers. These are model judgments; the secondary answering model and the reviewers share a model family. The direct header-citation audit separately checks the actual text and source coordinates. [Luna per-question results](../records/frozen-transfer-20261206/summary.json) · [Sol per-question results](../records/frozen-transfer-20261206/sol/summary.json)

## What went into the test

We archived the local reader and importer before two independent Codex agents chose the libraries. One selected five complete CODATA editions from 2006 to 2022, totaling 1,705 rows. These are scientific tables from one publisher, mechanically converted to Markdown. The other selected eight unmodified Homebrew governance and maintainer guides totaling 8,923 words. Each agent wrote ten questions and a source-backed answer key without seeing search results. The two panels contain 37,970 words in total and were searched separately. Reader manifest · [Table sources](../demo/frozen_transfer/tables/provenance.json) · [Prose sources](../demo/frozen_transfer/prose/provenance.json)

Every run started with the same top three passages for the user's exact question. This baseline already used headings in ranking and displayed each passage's section path. The nearby condition added the closest unseen text around those hits. The structure condition ran the existing reader's automatic selection of source lines. The two supplements had exactly equal source-text token counts for every question. Original document names, citation ranges and section paths were visible in every condition. Complete rendered packets could differ in length. The model received one search response and answered without tools. That isolates the quality of the first response. [Frozen protocol and replay instructions](../demo/frozen_transfer/protocol.md) · [Second-model replication](../demo/frozen_transfer/replication.md) · All 60 packets

## Where the evidence changed

On the tables, all three methods found every requested data row on seven of the nine positive lookup questions. Two searches missed a row from the requested edition. The structured supplement provided the original column labels, letting a reader verify which number gave the value and which gave its uncertainty. Under the original answer key, the full evidence reached the model on **3/10** passage questions, **4/10** nearby questions and **8/10** structured questions. One question compared two pressures, each reported with a single number, an “exact” marker and a unit. Giving those rows credit on their own changes the counts to **4, 5 and 8**. The tenth table question asked whether the table provided a correlation field at all. Its header gave the relevant evidence. Independent source audit

On the prose, all three methods delivered every required source on **8/10** questions. Every title or section heading automatically attached by the structured reader was already visible in the ordinary hit's section path. For example, the opening and closing deadlines for travel assistance appear in different parts of the AGM guide. The first search missed one of those parts, and adding a heading did not supply the missing instruction. An informative next test would follow the surrounding list or retrieve a second relevant subsection when a question asks for two stages. [Original AGM guide](../demo/frozen_transfer/prose/originals/How-To-Organise-the-AGM.md)

## Time and tokens

| Answering model and library | Median seconds, passages / nearby / structure | Total model tokens, passages / nearby / structure |
|---|---|---|
| GPT-6-Luna, tables | 5.59 / 5.50 / 5.41 | 125,678 / 126,459 / 126,605 |
| GPT-6-Luna, prose | 5.68 / 5.45 / 5.51 | 118,263 / 119,349 / 119,322 |
| GPT-6.2-Sol, tables | 5.76 / 5.70 / 5.79 | 146,213 / 146,925 / 147,092 |
| GPT-6.2-Sol, prose | 6.28 / 7.02 / 6.11 | 138,924 / 140,461 / 140,267 |

Each cell covers ten questions. Seconds measure the Codex call through final answer, including client overhead. The separately timed local search adds under one millisecond at the median in each group. We ran fifteen interleaved warm searches per question and condition. Median search times for passages / nearby / structure were 0.21 / 0.25 / 0.54 ms on tables and 0.23 / 0.27 / 0.91 ms on prose. Nearby selection received the matching budget from the experiment. Ingestion, quota checks and judging are excluded. Warm search measurements

Across twenty questions, structure consumed **0.8% more full-session tokens than passages on each model**. The rendered source packets themselves grew 7% on tables and 22% on prose. Most of the full input was the fixed Codex client context. Provider totals include input plus output, counting cached input once. Cache hits varied between arms. Structure was quicker than nearby text on 7/10 prose questions with Luna and 9/10 with Sol. Median paired savings were 0.06 and 0.52 seconds, respectively. Table timings varied in direction by model. One timed answer per condition and question gives limited evidence for a repeatable speed effect. Luna timing and usage · Sol timing and usage

## Scope

These are public sources held out from reader development, with fresh questions written by the two source selectors. The models may have encountered similar material in training, so the evaluation also checks support from the exact delivered passages. The frequency of these questions in customer traffic is unknown. The experiment spans one table family, one prose collection, two answering models and one run per model, question and condition. It covers Markdown and a mechanical Markdown projection. It does not establish results for arbitrary dropped PDFs or native workbooks. The agent could not make a second search, so the test cannot estimate savings from avoiding a later model call. Retrieval ran locally using SQLite full-text search. All model work used included Codex quota. Azure spend was zero.
