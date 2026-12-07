# Finding a section by subject in a local MCP library

**Use searchable authored headings as the local demo default.** In a library of twelve Git manuals, the assistant produced fully supported answers in all three configurations. Adding heading search reduced model decisions from 137 to 101 and total answering input by 26%. Generating descriptions saved three further decisions and made more relevant sections discoverable. There was no measured improvement in answer accuracy. Offline comparison of every answer and source

## Show this to the study

Ask whether a fictional works team can buy a replacement pump from a single supplier and who must sign. The assistant reads the exception in the purchasing rules and looks up authority code R-17 in a different document. In the two tested versions, changing one signer in the register changes the cited answer from East Dock Controller to Works Assurance Lead. Each answer used five real tool calls through Codex's native MCP client. Old register references were rejected when used against the other version. This demonstrates that the answer follows the stored source. It is a separate acceptance example. [Two-version pump demo and exact commands](../demo/section_discovery/example-policy/README.md)

The library searches two kinds of records. Passage records carry original text. Section records carry a heading path, a document revision, a source reference and, optionally, a generated description. The agent can search for a section by subject even when its most relevant passage is absent from the first passage results. Opening a reference returns original lines and a citation. Every answer can be traced to what the agent actually received. The local implementation uses SQLite FTS5 with BM25 ranking. The Cosmos design would store library- and document-scoped search records and resolve versioned references against the canonical source artifact. The pilot does not measure physical Cosmos layout or Azure request charges. [Run the demo or connect an MCP client](../demo/section_discovery/README.md)

## The 24-question comparison

Twelve new Git 2.53.0 manuals supplied 130 authored sections and 246 passages. The questions included eight unnamed lookups, eight cross-document tasks, four detail checks and four questions the library could not answer. Some cross-document questions named the operations to compare. The question author froze the source locations and rubric before retrieval. Another process generated the descriptions from the originals alone. Each arm answered each question in two fresh sessions.

| Setup | Fully supported answers | Answered at opening | Model decisions | Median / p95 elapsed | Total answering input |
| --- | ---: | ---: | ---: | ---: | ---: |
| Passages | 48/48 | 2/48 | 137 | 21.92 / 34.15 s | 2,123,823 tokens |
| Passages and headings | 48/48 | 13/48 | 101 | 14.61 / 34.90 s | 1,581,215 tokens |
| Passages, headings and descriptions | 48/48 | 17/48 | 98 | 13.30 / 44.61 s | 1,544,679 tokens |

Each setup received the same three initial source hits when available. The two section-search configurations also received up to three section candidates. Two reviewers independently checked every answer against its rubric and its delivered citations. All positive claims required original evidence. A source-only diagnostic was specified for any missed question. All trials passed, so none triggered it. Git is familiar to the model, and the documents and questions are purpose-selected. The perfect scores leave the accuracy question open for harder libraries. Full scorecard · [Frozen protocol](../demo/section_discovery/evaluation/protocol.md)

Descriptions put a section containing the annotated evidence among the first candidates for **26 of 45 positive facts**, versus **10 of 45** for headings alone. These counts exclude repetitions. The assistant opened a section that it could have found only through a section result in seven description trials and two heading trials. Other reads used references also available through passage search or repeated a prior read. Independent review verified that narrower original citations supported the answers even where the full annotated window was absent.

Headings reduced median observed time by 7.32 seconds versus passage search. They used 25.5% less total answering input. Descriptions reduced the median by 8.62 seconds and input by 27.3%, but had the slowest p95. Creating the 130 descriptions used 12 additional model calls, 201,953 input tokens and 4,248 output tokens. These upfront costs can be reused across questions over the same source versions. Source-text totals, provider input, and elapsed time are distinct measurements. The quota-backed trials ran concurrently and included CLI startup and transport effects. The median order in the primary comparison persisted when restricting to trials without a connection fallback. Paired analysis and timing checks

## What we changed and retested

The assistant sometimes found the right section without receiving its decisive lines. We added a tool response that can return up to two original passages with citations alongside the section suggestions. We compared it with an equal-slot control that returned the next two ordinary passage hits. Both used identical hints and the same opening three passage results. We also corrected two generated descriptions of the merge manual after checking their original sections. One had blurred the distinction between selecting a merge strategy and supplying its options. Neither description had appeared in a primary answerer's results. The original descriptions and primary scores are preserved.

The follow-up used eight separately sealed questions covering new facts in the same manuals. The implementation and corrected descriptions were frozen before release of these questions. Each setup ran twice per question.

| Section-search response | Fully supported answers | Answered at opening | Model decisions | Source tokens delivered | Total answering input |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hints only | 16/16 | 6/16 | 36 | 22,056 | 571,701 |
| Hints plus additional global passages | 16/16 | 7/16 | 36 | 31,652 | 604,428 |
| Hints plus passages from suggested sections | 16/16 | 8/16 | 34 | 29,401 | 568,755 |

Section-guided passages saved two model decisions against either control. They delivered 33% more source text than hints alone and reduced answering input by about 0.5% against that control. The ordering of latency medians changed after excluding sessions with a connection fallback. We kept this feature available as an experimental option. Follow-up scorecard · [Follow-up design](../demo/section_discovery/evaluation/followup-protocol.md)

## Verification and scope

- All **586 source and discovery calls** from the 192 measured answers were replayed through newly started local MCP servers. Every response matched. The verifier checked every returned source against the corresponding frozen file. The source audit checked the Markdown projections against the original HTML. [Corpus verification](../demo/section_discovery/provenance/README.md)
- The timed study used isolated ChatGPT-authenticated Codex decisions, with a harness dispatching the actions the model selected over MCP stdio. The live demo separately exercised Codex's built-in MCP client. Both use the same search and reading service.
- All **384 blind answer grades** matched on the primary decision. A separate audit reviewed source coverage gaps, all primary abstentions, and potential rubric wording sensitivity. Independent review of the reserve checked every positive fact against the source actually cited. A CLI transport advisory interrupted an early batch. Eighteen completed decisions were recovered from their original outputs. The original and recovery receipts are preserved, and all measured tool responses were verified on the final implementation.
- **Incremental Azure spend was $0.** Retrieval, storage and search ran locally. Model decisions, description generation and model-assisted grading used Codex quota. No production index was deployed. A broader accuracy test should use long, overlapping private or newly authored document families with revisions and conflicting exceptions, and keep those families outside development.
