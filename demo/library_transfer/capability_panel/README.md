# Choose a reading tool for the source you found

Every reader sees the same three original hits. A single `read_source(hit, kind)` call can open nearby lines, a section containing the hit, or the original table row together with its printed headers. Each session can try twice, including unsuccessful attempts. The same verified file-backed operation sits behind each menu.

| Menu | What the agent sees |
| --- | --- |
| Static | One general description of the three operations and their token ceiling |
| Exhaustive | All three possibilities for each hit and their ceiling |
| Verified | The applicable operations for each hit and their exact source-token prices |
| Filewide | The types of structure found anywhere in the hit's file, shown for each hit, at the common ceiling |
| Regionwide | The applicable operations for each individual hit, at the same ceiling as filewide |

The two conventional controls return ranked 125-token passages or ranked passages with a neighbor. Both receive the same 1,200-token maximum and the same source scope. The third, fourth and fifth menus make it possible to distinguish the effect of showing an exact price from the effect of advertising an operation at a particular hit.

The three primary menus are counterbalanced across source families and model tiers. The two granularity menus and two conventional controls run in separate balanced stages. Provider totals include the entire native conversation, including tool handling and cached inputs. End-to-end time also includes CLI startup and shared scheduling, which varied between stages.

## The fresh library

There are 24 previously untested source documents with 78,833 words. Eight are financial report pages containing printed tables and surrounding prose, eight are entire papers with original section headings, and eight are works of fiction. The publisher supplies the active document for 20 questions. Four story questions contain an independently unique character or title and run across the whole library. The sources and questions were chosen before looking up their published answers. All three menu conditions and both supplements were sealed before loading those answers.

In the financial pages, 16 of the 24 opening hits lie entirely in prose. Five cross between a table and prose, and three lie entirely in a table. Seven hits offer a verified row read. The remaining table-only hit comes from a grid that the Markdown projection cannot safely recognize. The paper hits all have source sections. The prose-only story hits all permit nearby reading. This surface is implemented in [the local capability service](../capabilities/service.py).

Building the map from the 24 already projected source texts took 4.4 milliseconds in this run. Computing the hybrid indexes took 85.2 seconds from a cold local embedding cache. Generating all opening hits, menus and bounded original ranges took 18.8 milliseconds at the median. Those measurements begin with the published textual transcriptions and structured table grids. A deployment that starts with a PDF or scan must also account for its extraction stage.

## Replay locally

From the repository root run these offline commands. They check the existing model receipts and return the source text from the actual stdio tool.

```sh
.venv/bin/python -m demo.library_transfer.capability_panel.parity
.venv/bin/python -m demo.library_transfer.capability_panel.trial capability-menu-independent verify
.venv/bin/python -m demo.library_transfer.capability_panel.trial capability-menu-granularity verify
.venv/bin/python -m demo.library_transfer.capability_panel.trial capability-menu-passages verify
.venv/bin/python -m demo.library_transfer.capability_panel.results
```

The source-opportunity diagnostic uses publisher-marked lines when a complete reference can be mapped back to the original. It tries every allowed zero-, one- and two-action combination. Thirteen of the 24 questions had unambiguous complete source coordinates. Those coordinates provide a conservative measure of retrieving every marked paragraph or row. Blinded answer review still evaluates all 24 questions on both models.

[Main protocol](protocol.md) · [Frozen supplementary comparisons](supplement.md) · Source inventory · Agent input freeze · Real tool parity checks · Source-opportunity diagnostic
