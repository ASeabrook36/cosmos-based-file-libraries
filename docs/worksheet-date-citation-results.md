# Can agents cite a spreadsheet value and its date together?

**The repaired cell citation tied the current reader at 32 fully supported answers out of 36.** Requiring the exact square-bracket spelling initially scored 30/36. Every answer in both arms gave the requested facts correctly. The differences came from what the answers cited and one unsupported additional claim.

| Fully supported answers | Current date reader | New cell citation, original run | After punctuation repair |
|---|---:|---:|---:|
| GPT-6-Luna | 17/18 | 16/18 | 18/18 |
| GPT-6.2-Sol | 15/18 | 14/18 | 14/18 |
| Total | **32/36** | **30/36** | **32/36** |

The last column uses the same 36 raw treatment answers. Luna copied three valid issued IDs into two answers using typographic brackets or a grouped reference. The strict resolver rejected them. The local client now recognizes those exact IDs in either style. Two new blind reviews per affected answer accepted the restored evidence. All other reviews stayed fixed. Compared question by question with the current reader, the repaired reader gained two, lost two and tied on 32. [Original scores](../records/local-context-cell-citation-coverage-20261204.json) · [Punctuation follow-up](../records/local-context-cell-citation-coverage-spelling-20261204.json)

The local MCP reader can attach one citation to a dated worksheet value. Opening it shows the specific workbook revision, sheet, row label, value cell and ordered column headers. For example, the firing ledger records **36 accepted trays** for Bronze Fin. Its citation opens `F10 = 36`, `A10 = Bronze Fin`, the merged header `F3:G3 = April 12, 2026` and `F4 = Accepted trays`. The adjacent rework count has a different citation. [Original firing ledger](../demo/source_context/cell_citation_transfer/originals/kiln-shifts.xlsx)

### Where it helped and where it fell short

- **Two counts with repeated headers.** Sol's new answer linked each Ochre Finch count directly to its year, measure and source value. The current reader gave the right counts and Excel addresses. Its recognized citations opened only the header lines. Open the answers and click their citations
- **A number whose meaning depended on two other cells.** Sol correctly answered that loading time increased by six minutes. Its cell citation showed “6”, “Loading minutes” and a date interval. Neither header said that six represented a change. The current answer cited the two observations, **68 and 74 minutes**, which established both the amount and direction. Open the period comparison
- **Missing dates.** Each reader supported three of six absence answers across the two models. The treatment added no citations on those questions, and search packets were identical. Two paired scores moved in opposite directions as agents varied where they placed the header citation and what else they said.

Across the 30 positive model–question pairs, the repaired reader and the current reader each produced **29/30** fully supported answers. The agents used a cell ID on **29/30** eligible treatment answers. Of the eight single-value questions, Sol used a single reference on six with the new reader and zero with the current reader. Luna did so once versus zero. The clearest gain was a shorter path from an answer to its source. A date range by itself can still leave the meaning of a value ambiguous. All 72 raw answers and cited evidence

## What the experiment measures

An independent fixture author built three Excel workbooks and fixed 18 questions before seeing the new reader or any model answers. The workbooks cover kiln inspections, seed accessions and harbour turnaround times. They use repeated measures, competing dates and signed changes. Seven questions require two values. Three ask for dates the source does not contain. A separate checker read the original Excel XML and verified every target coordinate and header. [Questions and physical answer key](../demo/source_context/cell_citation_transfer/fixture.md)

Each of two models answered each question once with each reader, for 72 first answers. The current reader already highlights the selected value and its printed headers. In the comparison, the same value gained one copyable citation. Removing that field reproduced the entire current-reader response on all 18 questions. The new reader issued 38 citations across 15 positive questions, including every one of the 22 requested facts, and issued none on the three absence controls. Both arms received identical instructions allowing either source-line or cell citations.

A fully supported answer had to give every requested fact correctly, include no material unsupported extra, and explicitly cite the value, row label, and all governing headers for each claim. A valid line reference could earn full credit. A signed change could also be supported by both correctly dated endpoints. An absent-date answer needed the original header inventory. Blind reviewers judged the evidence attached to each claim. A second check verified those citations against the exact native coordinates and revision. Merely retrieving the right row earned no citation credit. [Prespecified scoring rules](../demo/source_context/cell-citation-transfer-protocol.md)

On the Ochre Finch question, the two Excel addresses in the current answer really do hold the two correct counts, **4** in `M28` and **0** in `G28`. A person opening the workbook can verify both. The benchmark measures what a client can verify by following the recognized references, which in that answer point to lines 4–6. [Original seed ledger](../demo/source_context/cell_citation_transfer/originals/seed-intake.xlsx)

## Size, time and scope

Across the same 18 questions, the extra citation fields added 620 input tokens for each model, about **34 per question**. Total output tokens were 1,452 versus 1,479 for Luna and 1,224 versus 1,228 for Sol, with the current reader first in each pair. Across the 18 local searches, the mean serialized packet grew from 3,487 to 3,565 bytes. Median search time in one pass, after initialization, was 0.37 ms with the current reader and 0.51 ms with citations. The model service rate-limited some calls during the run, which makes end-to-end timings unsuitable for judging speed. The experiment used included Codex quota and local storage. Azure spend was zero.

These counts describe single answers on three purpose-built workbooks. Both arms were explicitly asked to cite the date or scope for each value. The test does not estimate how often an arbitrary customer workbook has a supported layout or how often an agent independently asks for stronger evidence.

## Run it locally

The part that can carry over to Cosmos is the representation. Store a cell's workbook revision, worksheet name, native address, row-label address and ordered header addresses with its value. A search hit can then carry a short reference to that source record, and an MCP client can open it with one call. The local results measure that presentation choice. Cosmos throughput, request units and deployment latency would require a separate measurement.

Use the folder launcher to inspect the included workbooks, point it at a supported file library, or print configuration for a local MCP client. A single search returns the citation with the value. Opening it is optional. The server verifies the original workbook and binds each citation to what it has issued in that session. [Run the example or connect an MCP client](../demo/source_context/workbook-citation-quickstart.md)

```sh
.venv/bin/python demo/source_context/ask_cells.py \
  demo/source_context/cell_citation_transfer/originals \
  'How many accepted trays does the firing ledger show for Bronze Fin on April 12, 2026?'
```

The complete answer packets, resolutions, raw answers, reviewer decisions and usage are stored in the trial record. Replay the searches and grading evidence locally with the project environment. These commands use the recorded model decisions and make no new model calls.

```sh
.venv/bin/python demo/source_context/evaluation/score_dated_citations.py
.venv/bin/python demo/source_context/evaluation/score_dated_citations.py --spelling
```

To show the two examples away from this checkout, extract the offline package and open `index.html`. The linked originals, scores and trial data are included. Download the study offline demo
