# When the assistant opened a whole section after the Word parser repair

**Keep structure-aware indexing and heading navigation opt-in.** Both previously rejected Word files are now searchable. On the original nine questions, all three setups produced seven fully supported answers. The two structure-aware setups delivered considerably less source text. When the assistant could open a heading, it answered eight of twelve questions from the starting passages, used further searches or a single-passage read on two, and opened a whole section on two. One section read accompanied a better answer and one produced the same grade as a much shorter search. Full scorecard, answers, citations and actions

## What the assistant chose

| Choice with navigation available | Questions | What happened |
| --- | --- | --- |
| Answer from the ranked passages and their neighbors | Q01, Q04, Q05, Q07–Q10, Q12 | Six passed the strict rubric. These included an exact table lookup and all three questions about Cargo workspaces. |
| Search again or read an individual passage | Q03, Q06 | The grant answer passed after three searches. The T Levels answer used a passage read and two searches, then said to list five priorities where the pack allowed **up to** five. |
| Open the section containing a hit | Q02, Q11 | Both answers passed. Each section supplied a source detail missing from the initial passages. |

**A table row was enough for the berth timetable (Q01).** Both structure-aware answers cited the same two passages. They correctly reported ten new fishing berths in the first two years and ten further berths over the following three years, using 219 source tokens apiece. The default search delivered 3,985 tokens across its initial and follow-up calls and still missed the timetable. Its answer acknowledged that gap.

**A short search also worked for supplier quotes (Q02).** For a £68,000 item before VAT, the initial passages already established the choice of three quotes or tender evidence and the need to document the tender evaluation, scores and winner. Opening the 77-row section added the requirement to submit original quotes signed and dated by the supplier. The compact presentation found that same requirement with one search. Both answers supported all three required facts. The section route delivered 2,683 source tokens including the initial passages, compared with 430 for the search route.

**A whole procedure helped on the Word accessibility checklist (Q11).** The assistant opened 26 source rows for 627 additional tokens. Its answer explained how to distinguish Picture Tools from Table Tools, use View Gridlines to check for merged or split cells, and press Shift+F1 to find “Repeat as header row” in Reveal Formatting. It passed all three checks. A targeted search in the compact presentation also supplied the evidence for all three. That answer correctly gave the gridline and header-row checks, but named only Picture Tools in its first step and missed the required comparison with Table Tools. Opening the section coincided with a better answer here. Both routes had enough evidence by the time they answered.

## Scores and source text delivered

The original cohort used the shore-facilities grant guide, the T Levels student pack and the Cargo workspaces proposal. Both indexes published all three files. The default index stored 79 searchable passages containing 20,557 indexed text tokens. The structure-aware index stored 1,466 smaller passages containing 25,416 indexed text tokens. Before the repair, the two structure-aware presentations had each passed 3/9 with only Cargo available. [Earlier comparison](local-structure-comparison-20261203.md)

| Original nine questions | Strict passes | Literal-question passes | Facts supported by citations | Source tokens delivered | Total answering model input tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default index, compact passages | 7/9 | 7/9 | 23/26 | 23,602 | 250,366 |
| Structure-aware index, compact passages | 7/9 | 7/9 | 24/26 | 6,413 | 230,158 |
| Same index, heading navigation available | 7/9 | 7/9 | 24/26 | 8,541 | 257,604 |

The extension added the GSA *Microsoft Word 2013 Detailed Checklist* to the library. Its three questions targeted that checklist, selected in the earlier study because both indexes could already read it. Both indexes now searched all four documents.

| Three checklist questions | Strict passes | Literal-question passes | Facts supported by citations | Source tokens delivered | Total answering model input tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Default index, compact passages | 2/3 | 3/3 | 8/9 | 3,921 | 45,183 |
| Structure-aware index, compact passages | 1/3 | 2/3 | 7/9 | 1,206 | 59,296 |
| Same index, heading navigation available | 2/3 | 3/3 | 8/9 | 1,439 | 60,798 |

A strict pass required all prespecified facts to be correct, citations to the delivered evidence and no material unsupported additions. The literal-question review relaxed two wording requirements. For Cargo, explaining joint workspace dependency resolution sufficed without explicitly ruling out lockfile concatenation. For contrast, all three answers gave the requested minimum for 12-point text (4.5:1) and correctly rated dark green on yellow (6.29:1) and orange on yellow (1.5:1). The strict rubric also required saying that the minimum applies to smaller text. The literal review changed only the contrast result.

## What the replay verified

- **Word ingestion.** The parser now distinguishes drawing geometry from tracked changes, reads supported text boxes once, preserves the font and character code of Word symbols, and includes table cells wrapped in content controls. An independent comparison against the original Word XML checked all 2,981 main-body paragraphs across the three Word files, including table positions, lists and authored headings. Across the two repaired originals, it also verified 20 text boxes and 47 inline symbols. The shore guide yielded 737 searchable passages and the T Levels pack yielded 714. The pack has no authored outline headings, so its layout supplies no whole-section actions. The audit covers source text and structure. Visual layout, inferred symbol meanings and interactive form behavior are outside its scope.
- **Equal starting evidence.** For each question, both structure-aware presentations began with identical ranked hits, neighbors, passage text, order and citation IDs. Navigation added heading ancestry, section size, and choices to open the section or outline. A section read returns the source owned directly by that heading, with authored subsections available separately. The default index used its own passage boundaries. Independent reranking matched all 156 hit IDs across 52 searches. Rebuilding both indexes with the final parser reproduced every stored passage and vector. Replaying all 36 sessions against those rebuilt indexes reproduced all 57 responses the assistants actually saw. This replay tested authored headings and source passages. Generated section summaries were outside the experiment.
- **Question and scoring controls.** Each setup answered the same twelve previously frozen questions in a fresh context, once each. Two blinded reviewers graded all 36 answers, with four strict adjudications and a separate review of the two wording-sensitive questions. A single run per setup leaves room for ordinary differences in search wording and answer phrasing. A pre-existing sentence splitter also dropped a closing parenthesis in four default passage deliveries. The original source reads and all required facts remained intact.
- **Regression tests.** The full local suite passed all 2,402 tests. A focused run on the final code passed 176 Word parser, source-fidelity and compact API tests, including the status labels for fields and lists inside a text box.
- **Cost and limits.** Local storage, MiniLM embeddings, exact cosine ranking and version-pinned source reads ran without Azure. Answering and grading used ChatGPT-authenticated Codex quota. Incremental Azure spend was **$0**. Search returned three hits plus available immediate neighbors. The assistant had up to three further calls and a 6,000-source-token ceiling per response. The tables count delivered passage text across calls, including rereads. Total answering model input also includes instructions, conversation and tool metadata. Heading navigation delivered less source text than the default in both groups, yet consumed more total model input in each. Production Azure rankings, latency and charges remain unmeasured.
