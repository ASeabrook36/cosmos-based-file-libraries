# When document structure improves file-library search

**A passage can find the right place and still leave out the fact needed to answer.** In one test, search found the table row naming the park that hosted an event in 2013. The question asked when that park was founded. The host cell linked to an article containing the missing year. Returning the row and the linked sentence gave the reader evidence for both parts of its answer.

This is the strongest case for preserving relationships when files enter a library. **Within a file**, structure tells the reader what a value means. **Between files**, a reference can tell the reader where to find another fact. Across two libraries deliberately tested on linked questions, following the original links produced **15 more fully supported answers in 64 attempts** than ordinary passage search. Across a general mix of workplace questions, selective structured retrieval **tied nearby text**.

[Run the local demonstration](#run-the-local-demonstration) · [See where it helped or hurt](#where-did-it-help-tie-or-hurt) · [Test it against an existing library](#test-it-against-an-existing-library)

## What it means to traverse a relationship

The diagram follows the park question. The boxes are things the library can reopen in the source. The arrows are relationships it can follow. Together they form a small graph.

```mermaid
flowchart TD
    accTitle: From a search hit to a cited answer
    accDescr: Search finds an event row. Inside the table, the host column identifies the park. Across sources, the host cell links to an article giving the founding year. The answer cites both.
    Q["When was the park that hosted the 2013 event founded?"]
    subgraph T["Within one source · event table"]
      R["Matching row · 2013 event"]
      H["Host cell · Santa Cruz Beach Boardwalk"]
      R -->|"read the field labeled Host"| H
    end
    subgraph A["Second source · park article"]
      F["Article passage · founding year 1907"]
    end
    Q -->|"passage search finds"| R
    H -->|"follow the cell's original link"| F
    R -->|"evidence for which park"| E["Answer · 1907, citing the row and the article"]
    F -->|"evidence for the year"| E
```

At ingestion, the system can assign addresses to rows, cells, headers, passages and link destinations. The author supplies the layout or hyperlink; the system records where it leads. At question time, the same search interface can return the original hit on its own or follow a recorded connection and return the supporting material together. In an ordinary spreadsheet, the entire trip might stay inside one file: from a number to its row label, year and units. A missing link or ambiguous destination calls for ordinary search or an explicit uncertainty. [Park example and worked comparisons](library-transfer-20261206.md)

## Where did it help, tie or hurt?

“Ordinary passages” means ranked text chunks. “Nearby text” means a separate experimental control that also returns adjacent text. An existing file library may use either, both, or a different policy. Its own current configuration is the baseline for an integration decision.

A **fully supported answer** gives the requested result and cites evidence for its material claims. Higher is better. Each comparison uses the same questions for both methods and counts one attempt per question per model.

| Situation | Effect on fully supported answers | Speed and token trade-off |
|---|---|---|
| **Within one file.** The correct financial table was already known. With a tight 160-token evidence budget, return the relevant rows with their headers. | **Helped. 10 more in 48 attempts** (40 vs. 30 for the ordinary reader at the same budget). With 900 source tokens, the ordinary reader reached 38/48. The advantage was largest when space was tight. | No reliable reduction in end-to-end time or total model tokens. [Financial-table results](../records/library-transfer-20261206/native-financial-rows/paired-financial-results.json) |
| **Between sources.** Search the library for the right table, then follow an authored link from a row to a supporting article. | **Helped. 15 more in 64 attempts** than ordinary passages (42 vs. 27) and **20 more** than nearby text (42 vs. 22). The test comprised 32 questions across two libraries, answered by two models. | About 900 source tokens for each method. Following links was **slower** than nearby text, 15.5 vs. 11.7 seconds median. [Linked-source results](../records/library-transfer-20261206/linked-tables/library-supported.json) |
| **Mixed workplace files.** Automatically add verified evidence when the service recognizes an applicable operation. | **Tied nearby text** (25 vs. 25 in 180 attempts) and gave **one more** supported answer than ordinary passages (25 vs. 24). The operation applied on only 3 of 90 questions. | All three averaged about nine seconds of model answering time and about 2,280–2,290 total model tokens. [Mixed-library results](../records/library-transfer-20261206/workspace-offline/strict/all-readout.md) |
| **Mixed workplace files, agent chooses.** Give both agents the same search hits. Offer one agent extra ways to open context or calculate from a table. | **Scored worse in this test. Two fewer in 90 attempts** (9 vs. 11 with the ordinary menu). This small difference is weak evidence about accuracy. | The richer menu also used **308 more model tokens** on average (2,078 vs. 1,770) and took **2.9 seconds longer** at the median (11.5 vs. 8.6). [Tool-choice results](../records/library-transfer-20261206/workspace-chooser/strict/readout.md) |

The mixed-workspace tests covered logistics, operations and research. Two sizes of one local model family answered the questions. A separate automated grader evaluated their cited evidence; an audit found it could credit an answer that omitted a requested value. The near-ties provide little basis for claiming a library-wide improvement. [Answer audit](../records/library-transfer-20261206/workspace-transfer/answer-audit.md)

**A special case for libraries that already hold multiple editions.** In software and legal collections, showing changes between available editions yielded 72/96 supported answers, compared with 42/96 for passages and 48/96 for nearby text. Listing the relevant editions alone scored 70/96. This finding applies when the library has identifiable editions and people ask what changed. The table-header and authored-link methods above work without version history. [Edition comparison](../records/library-transfer-20261206/versioned-library/native-readout.md)

## What to build first

Keep short passages searchable across the whole library. Preserve the addresses and relationships that files already supply, and let the retrieval service follow a connection when it supplies evidence the initial hit lacks. A single file may need several ways of reading it: 32 distinct files in the fresh workspaces contained both ordinary text and table cells. [Source inventory](../records/library-transfer-20261206/workspace-transfer/source-shapes.json)

This is graph traversal over **verified source relationships**. A formal knowledge graph could also propose that two names in unrelated files refer to the same project, customer or incident. That would create a new connection requiring its own evidence and update rules. The measured gains above support preserving and following relationships the library can verify. Whether inferred connections pay for their construction and upkeep remains an open research question.

## Run the local demonstration

From a clean clone of this repository, run the following command in the repository root with Python 3.12 or newer. It uses the Python standard library and two temporary HTML files. It needs no model, credentials, cloud account or installation step.

```sh
python3 -m demo.library_transfer.replay_relationships
```

The demo starts at a known matching row. It reopens the row with its two original column headers, follows the host cell’s authored link to the relevant section of the second file, and prints the sentence with its source coordinates. Changing the destination file then causes the old citation to be rejected. The script also reads the published numerical records for the financial-table, linked-source, edition and mixed-library comparisons. Those counts are recorded experimental results. The command demonstrates evidence assembly and citation integrity; it does not rerun search ranking, model answering or grading. [Runnable example](../demo/library_transfer/replay_relationships.py)

**How much can be reproduced from the public repository?** The example above can run from the checkout alone. The source, protocols and aggregate measurements are available for inspection. Recreating every historical answer and grade from the checkout alone is not possible: the public measurement export omits raw model responses and source texts. An independent benchmark run also requires the relevant corpus snapshots, local search dependencies, and access to answer and grading models. The linked-source protocol identifies the public table and article datasets. [Linked-source protocol and datasets](../demo/library_transfer/linked_tables/protocol.md) · [Financial-table evaluation code](../demo/library_transfer/eval/native_financial_rows.py) · [Publication contents and limits](../records/published-measurements/README.md)

## Test it against an existing library

1. **Record what the current service returns.** Keep its actual ranking and context settings. If it already supplies a column header or resolves a reference, count that capability in the baseline.
2. **Change one thing at a time on the same hits.** Within a file, add the original row label, year and units to a matched value. For a cross-file question, try returning the linked source excerpt with the originating row. Keep the same model, questions and evidence budget. The local MCP implementation exposes passage, nearby and structured modes for a supplied directory. [MCP setup and comparison commands](../demo/library_transfer/linked_tables/html_demo.md)
3. **Measure benefit and reach.** Include ordinary lookups as well as questions that need headers or links. Grade each answer against the originals using only the evidence it cites. Report wins and losses, how often a usable relationship existed, elapsed time, tokens and ingestion cost. A method that wins on link questions can still have little effect across the whole library.

[Detailed engineering findings](library-capability-decision.md) · [Experiment survey](library-transfer-20261206.md) · [Published measurements](../records/published-measurements/README.md) · [Research implementation](../demo/library_transfer/)
