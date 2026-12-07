# Verified table citations in the local file-library reader

**One more answer became fully supported on the unfamiliar mixed library, from 31/40 to 32/40 (77.5% to 80%).** Across 20 questions on two models, the change added about 5 milliseconds per answer, zero answering-model tokens and zero extra calls. All 34 factually correct answers remained correct. No Azure resources were used. Open the answer that improved · [Paired results](../records/default-citation-trial-20261206/summary.json)

| Question type | Answers | Fully supported with ordinary citations | Fully supported with verified citations | Factually correct in both |
|---|---:|---:|---:|---:|
| Table data | 14 | 10 | 11 | 13 |
| Rules in prose | 14 | 13 | 13 | 13 |
| Table data and a prose rule | 12 | 8 | 8 | 8 |
| **All** | **40** | **31** | **32** | **34** |

Luna stayed at 14/20 fully supported. Sol went from 17/20 to 18/20. Four links were added across three answers. Twelve of the 14 table answers already cited every row and heading from the answer key, often because their original citations covered most of a short table. A header was the *only* missing piece of the specified evidence for exactly one answer. That answer gained full support. None lost it. In a prior panel deliberately selected for table questions, the same approach made 35 more of 144 answers verifiable. Both numbers are plausible for their respective question mixes. [Source-by-source audit](../records/default-citation-trial-20261206/source-support-audit.json) · [Prior results across scientific, economic, Office and other tables](table-citation-lab-20261206.md)

## What changed for someone using the reader

Ask a question using the ordinary local reader. If the answer cites a table row, the reader checks the row against the source revision and checks which column headings were delivered in that session. When the relationship is verified, clicking the answer's citation opens the original row and its headings together. The user can tell which value means arrival time, departure time, distance or something else. Ordinary text keeps its line citations. A row with missing or ambiguous headers keeps its ordinary citation too. The local command prints the path to an HTML copy with working links. [Try the reader](../demo/default_citation_trial/README.md)

The model still searches the library, chooses evidence and writes its answer. This change runs afterward. It can make a correct answer checkable. When the model picked the wrong row, missed an exception or made an inference that the sources do not support, a verified link can make that mistake easier to spot. Fixing it requires better retrieval or reasoning.

## How we tested it

An independent fixture author used the full public GTFS Schedule Reference and its publisher's example transit feed. The library had 12 documents, including the 929-line specification and 11 files projected from CSV, with 74 example records in total. The files, 20 new questions and expected evidence were locked before the first answer. Seven questions asked about table data, seven asked about rules in prose, and six required both. These are real published sources containing *example* transit data. They form a deliberately chosen library, so its mix of questions cannot estimate an average across customer libraries. [Source files and provenance](../demo/default_citation_trial/fixture/provenance.json) · [Locked questions](../demo/default_citation_trial/fixture/gold.json)

Each question went through the normal MCP reader on GPT-6-Luna and GPT-6.2-Sol. The baseline was the existing local reader, which already returns headers in some search results. We kept the exact model answer and source calls, then opened its citations both ways. That pairing measures what the default itself changes. Two blind model reviewers assessed factual correctness and whether the citations supported every material claim. Disagreements went to a third reviewer. A separate audit compared cited rows and headers with the original source coordinates. Six independent opt-out runs measured ordinary run-to-run variability. [Evaluation protocol](../demo/default_citation_trial/protocol.md)

The graders evaluated 43 distinct answer presentations and used one third review. The source audit found all predeclared evidence at the cited coordinates for 35/40 ordinary and 36/40 verified presentations. These totals can exceed fully supported answers because a model can cite the right text and still misstate or omit a fact. One grading judgment is debatable. The question asked what a shuttle operator keeps regular. Sol supplied the right interval and operating rule, but the key also required the absence of a fixed schedule. The reviewers deducted for the omission in both presentations. The table retains the original scoring. Blind decisions · Shuttle question and answer

We also asked both models four questions in a separate library containing a short story and a software license. All eight answers kept exactly the same cited evidence. One fiction answer called Jim's watch Della's gift to him. A table link has no bearing on that mistake. These checks establish neutrality on the sampled prose. [Prose sources and method](../demo/default_citation_trial/prose_check/README.md) · Luna answers · Sol answers

## Time and model tokens

| Fresh primary answers | Luna | Sol |
|---|---:|---:|
| Median end-to-end CLI time | 8.79 s | 12.96 s |
| Median provider input + output tokens per answer, including cached input | 38,701 | 62,439 |
| Successful retrieval calls across 20 answers | 25 | 36 |
| Additional calls or tokens for verified citations | 0 | 0 |

On the same 40 completed traces, timing both presentation modes five times gave a median **4.91 ms added** including saving the trace and its clickable evidence. Individual answers' median overheads ranged from 0.02 to 5.43 ms. The six separate opt-out runs produced slightly different model actions and wall times. The paired measurement isolates the change to the reader. [Per-question timings and model usage](../records/default-citation-trial-20261206/summary.json)

A separate warm local check added unrelated files until the library held 10, 100 and 500 Markdown documents. Preparing two table links took 0.38, 0.39 and 0.39 ms for one fixed answer on a small cited file. The primary trial also involved the much longer transit specification. These costs depend on the documents and source packets being checked. Native Word and Excel citations require checking the original Office files and can incur a library-wide verification cost. Search-index construction, Cosmos request units and network latency were outside these local measurements. Library-size check · [Native Office measurements](table-citation-lab-20261206.md)

## Two answers to the same timetable question

**One question shows both the benefit and its limit.** Both models said CITY2 buses were ten minutes apart at 08:30 and thirty minutes apart at 11:30. Sol cited lines 9–11. Those lines contain the two correct CITY2 records. The new link opens line 3 with them, labeling the start and end times and identifying the last column as `headway_secs`. Luna cited lines 7–10. The second time band's 1,800-second row in that span belongs to CITY1. The necessary CITY2 record is on line 11. Its link opens the same genuine headings and still leaves the second claim unproved. Open Sol’s answer · Open Luna’s answer · [Check the source](../demo/default_citation_trial/fixture/originals/sample-frequencies.md)

## Where this can generalize

The useful dividing line is the **kind of evidence a question needs**. One document can contain several kinds. A paper might have a results table, a paragraph stating its limitations, and a methods section defining its cohorts. Opening the table headers helps check a numerical comparison. It cannot supply the study's limitations or tell the reader how the authors defined a cohort.

| Evidence a reader needs | Where it occurs | What this default contributes |
|---|---|---|
| A value plus its period, unit or category | Prices, economic series, scientific results, business reports, compliance schedules, incident timelines, clinical measurement tables | Directly applicable when the source format exposes a supported, verified row–header relationship. A test on published data does not validate clinical or regulatory decisions. |
| A rule plus its scope, exception, definition or effective revision | Contracts, policies, compliance manuals, application instructions, business procedures | Table headers can help with schedules embedded in these documents. For prose clauses, the useful next relationship is the clause and its qualifying text. That needs its own test. |
| An event, step or accomplishment plus its surrounding context | Incident narratives, technical wikis and walkthroughs, resumes, job and college applications, clinical notes | A section, timestamp, role, prerequisite or earlier event may matter more than a column label. The default adds value only to eligible tables within these files. |
| Wording, motivation or interpretation across passages | Fiction, essays, scientific discussion, open-ended interview or application responses | Ordinary citations still work. A question about character motivation can need several passages even when each quoted line is genuine. |

The broader design for a Cosmos-backed library is to keep passage search for discovery and preserve source relationships that the reader can verify. For a table that relationship can be a row, its header, and their source revision. For a manual it might be an explicit reference and its unique destination. In an earlier test on two constructed libraries, returning a clearly referenced entry with the search result raised complete evidence retrieval from 56/64 to 64/64 run pairs. Conversely, an earlier test on Homebrew governance prose found 6/10 fully cited answers on both models with either passage search or the structure-aware reader. Those results concern separate features and demonstrate why each relationship needs its own holdout. [Reference experiment](inline-reference-trial-20261204.md) · [Unfamiliar table and prose experiment](frozen-reader-transfer-20261206.md)

The transit test gives a concrete reason to investigate prose next. Luna found Amargosa Valley's coordinates and the description of the feed version field. It missed the definition of *dataset* near the front of the specification, which says that altering a dataset creates a new version. A table link could never complete that answer. A next test would give one agent the ability to open the governing definition from the matched passage, give the other an equally large nearby excerpt, and measure complete evidence, time and tokens on unfamiliar policy, incident and technical documents. Actual answer and source calls · [Original specification](../demo/default_citation_trial/fixture/originals/gtfs-reference.md)

For speed, the tool logs point to a different opportunity. Across seven questions Sol made 12 unsuccessful table lookups using a guessed table name or filename. The service required a reference that it had issued. Making the usable reference easier to select from a search hit is a testable tool change. The timing results here include those failed attempts. Example lookup attempts

## Reproducing the results

The full repository test run passed 2,882 tests. A focused run on the final citation code passed all 19 selected tests. Both models' captured answers, reviewer events and source-coordinate audit replayed offline. Ruff passed for the reader, focused test and evaluation scripts. The frozen question-fixture generator retains 16 overlength lines of fixture text. [Offline replay commands](../demo/default_citation_trial/replay.md) · [Independent checks](../demo/default_citation_trial/README.md)
