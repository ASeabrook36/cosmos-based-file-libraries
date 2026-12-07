# Can one citation prove a table value and what it means?

**Yes. Both models produced more fully supported answers when a single citation could open the row and its column headers.** The current reader already delivered every required original row and header. The improvement came from making those sources easier to cite together. Click the two citations in a real answer

## Answer results

Each model answered all 16 questions once with each reader. A fully supported answer had to supply the correct facts and cite original evidence for every material claim. Ordinary line citations and equivalent original evidence received the same credit as combined citations. A comparison could need two rows or more.

| Model | Fully supported, current | Fully supported, combined citation | Newly supported / lost / tied | Factually correct, current → combined |
|---|---:|---:|---:|---:|
| GPT-6-Luna | 8/16 | 12/16 | 6 / 2 / 8 | 15/16 → 14/16 |
| GPT-6.2-Sol | 12/16 | 14/16 | 2 / 0 / 14 | 14/16 → 14/16 |

On print-media questions, fully supported answers went from 2 to 6 of 8 for Luna and 5 to 6 for Sol. On planetary questions, Luna stayed at 6 of 8 with two gains offset by two losses. Sol went from 7 to 8. The combined figure moved from 20/32 to 26/32, an increase of 18.75 percentage points. Those are repeated observations on 16 distinct questions. [Paired results and individual cases](../records/row-header-trial-20261206/summary.json)

Two independent, fresh GPT-6.2-Sol review sessions graded each answer using the locked key and original lines. Before grading we replaced every issued identifier in the answer with its actual source coordinates. Reviewers saw neither labels, answering-model identity, timing nor counterpart answers. A third blind review decided the two cases with conflicting judgments. The Sol answerer and reviewers use the same model family. Rubric and plan · Verdicts and review receipts

Luna used the combined citations on 13 questions and Sol on 15. Every one of those 28 answers cited exactly the rows needed by the question. One example involved two CUPS entries both named B1. Luna's current-reader answer gave their common width (2,064 points) and both lengths (2,918 and 2,920 points), with a citation to a passage that left out the header. Its new answer cited both B1 rows; each citation opened the header identifying width and length in points. Correctly selected evidence still allowed errors. On a planetary question Luna cited the correct Makemake row and its header but said no uncertainty was printed for its mean radius; the row printed ±7 km. Citation choices against original coordinates

### Check against exactly what the questions asked

The locked answer key expected extra detail on six questions. For example, a question asked which paper size was widest and how wide it was. The key additionally specified the widths of the runners-up. An independent auditor who had no access to the answers or scores identified those six cases, and fresh blind reviewers rescored all 24 affected answers using just the requested facts. Fully supported scores became **8 → 12 of 16 for Luna** and **14 → 16 of 16 for Sol**. Each model's net citation gain was identical under both interpretations. For factual correctness alone the question-only counts were 16 → 14 for Luna and 16 → 16 for Sol. The follow-up kept the original experiment and judgments intact. Question wording audit · [Sensitivity results](../records/row-header-trial-20261206/question-only/summary.json)

## What changed

When a search result contains both a data row and its governing column headings, the local MCP reader places a copyable citation beside the row. Opening it returns exactly two pieces of the original source, the header line and the selected row, with their original document locations. Selecting a row in a comparison still requires choosing the correct table and edition. The public reader accepts an ordinary document and line citation as well. [Reader implementation](../src/fli_demo/row_header_citations_mcp.py) · [Frozen experiment](../demo/row_header_trial/protocol.md)

The tested implementation supports flat Markdown tables with one nonempty, unambiguous header for each column. The identifier is bound to a library snapshot, so it can reopen in another process or a copy of that snapshot. A change to the library inventory or a document revision produces different identifiers. The trial used Markdown projections of the source tables. Native workbooks with merged or nested headings require the existing worksheet-specific reader. [Reader tests](../tests/test_row_header_citations_mcp.py)

## Fresh source material

An independent Codex agent selected two public collections and wrote the questions and source-quoted answer keys before examining the reader's output. The CUPS table contains 183 print-media definitions, including duplicate names with conflicting dimensions. Two NASA/JPL tables contain eight planets and five dwarf planets. Their mass columns have different unit scales. The original HTML variable and unit headings were joined column by column in the Markdown projection. Some measurements contain uncertainty or an explicit unknown. [CUPS provenance](../demo/row_header_trial/fixture/cups/provenance.json) · [NASA/JPL provenance](../demo/row_header_trial/fixture/jpl/provenance.json)

Each model answered the same eight questions per family in each condition. Every question, passage, row, header and piece of underlying source text was identical across conditions. The treatment displayed the copyable identifiers and a sentence explaining what they open. Both models could cite original lines with either reader. Each independent session received a single search result, with no follow-up calls or outside knowledge permitted. Trials used a balanced order reversed across models. The questions exercise citation use when the evidence is present. They cannot establish how often first search finds that evidence in general traffic.

The independent source audit found all 23 required facts in both readers' packets. We opened every offered identifier using the public resolver in a fresh reader instance and independently checked both returned lines against the same original table and revision. There were 683 appearances across the 16 searches, covering 196 distinct rows. Source audit · Released inputs

## Cost of labeling the rows

Across the 16 questions, the text sent back by the reader grew from 21,887 to 30,299 tokens (+38%). Each eligible visible row got its own identifier. The eight print-media questions accounted for 7,177 of the 8,412 extra tokens because their search hits contained many short rows. The eight planetary questions accounted for the remaining 1,235. Both models received exactly the same packets.

| Model | Full-session tokens, current → combined citation | Median seconds through final answer, current → combined citation |
|---|---:|---:|
| GPT-6-Luna | 202,021 → 210,615 (+4.3%) | 3.99 → 4.35 |
| GPT-6.2-Sol | 234,816 → 243,295 (+3.6%) | 4.52 → 4.53 |

The provider totals count input plus output with cached input counted once. They include the Codex client context, which is why the percentage increase is smaller than the increase in the retrieval packet alone. Times include the Codex call and client overhead. Index construction, offline verification and judging are excluded. No speed gain was observed. The study used included Codex quota with a limit check before each model call. Azure spend was zero. Luna measurements · Sol measurements

## Reproduce locally

From the repository root, search the print-media library and paste any returned identifier into the second command. Use just the module and corpus arguments to start the MCP stdio server. The public tools are named `search_passages` and `open_row_citation`.

```sh
.venv/bin/python -m fli_demo.row_header_citations_mcp --corpus demo/row_header_trial/fixture/cups/originals --search 'How do the two JIS B1 definitions compare?'
.venv/bin/python -m fli_demo.row_header_citations_mcp --corpus demo/row_header_trial/fixture/cups/originals --open '<returned identifier>'
```

Replay the recorded packets, model events and blinded grades using the local artifacts. These replay commands require no model calls.

```sh
.venv/bin/python demo/row_header_trial/prepare.py --verify
.venv/bin/python demo/row_header_trial/run_answers.py --verify
.venv/bin/python demo/row_header_trial/grade.py
.venv/bin/python demo/row_header_trial/summarize.py
.venv/bin/python demo/row_header_trial/question_scope.py
```
