# Read persisted worksheet cells through MCP

**South Dakota’s Vintage 2025 population increased by 7,984 from July 2024 to July 2025 and by 48,438 from April 2020 to July 2025.** Both printed columns say “Number.” The worksheet's merged headers identify the periods. The optional store-backed reader returns both original values, the complete ordered header paths, the printed title and release date, and citable source slices.

Build an index from the six included original Census workbooks. Choose a new local filename for the database. Run these commands from the repository root.

```sh
.venv/bin/python -m fli_demo.worksheet_store build /tmp/the study-census-worksheets.sqlite \
  --layout shared --library census \
  demo/source_context/libraries/census/originals/*.xlsx \
  demo/source_context/public_census/earlier_editions/originals/*.xlsx

.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/census \
  --worksheet-store /tmp/the study-census-worksheets.sqlite \
  --cells '{"row":"South Dakota","workbooks":["census25-chg.xlsx.md"],"columns":["P","R"]}'
```

| Printed evidence | Native address in `census25-chg.xlsx`, sheet `NST-EST2025-CHG` | Source citation |
| --- | --- | --- |
| Annual and cumulative population change, April 2020 through July 2025 | `A2:W2` | `census25-chg.xlsx.md:L2` |
| Change, July 1, 2024 to July 1, 2025 → Number | `P3:Q4`, then `P5` | `census25-chg.xlsx.md:L3-L5` |
| Change, April 1, 2020 to July 1, 2025 → Number | `R3:S4`, then `R5` | `census25-chg.xlsx.md:L3-L5` |
| .South Dakota, annual 7,984, cumulative 48,438 | `A52`, `P52`, `R52` | `census25-chg.xlsx.md:L52` |
| Release Date, January 2026 | `A71:W71` | `census25-chg.xlsx.md:L71` |

In the earlier `NST-EST2023-CHG.xlsx` workbook the *same two addresses* contain 29 and 21. There they are national ranks for annual and cumulative change. Each result includes the workbook hash, worksheet name, snapshot hash and revision so these two interpretations stay distinguishable. Both original header paths and values

## Connect a client

Print a configuration that includes the store and the selected library. Give the emitted server entry to a local MCP client.

```sh
.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/census \
  --worksheet-store /tmp/the study-census-worksheets.sqlite --client-config
```

Use `read_worksheet_cells` with the JSON arguments in the first example. The tool accepts one listed workbook per call and up to twelve physical column letters or header phrases. Omitting columns returns a page of up to 24 cells, each with its physical address and original header cells. To continue, pass `nextOffset` as `offset` and `worksheetStore.revision` as `expected_revision`. Duplicate printed labels return all original matching rows. A miss returns zero rows and zero source ranges. Add `--json` to the one-off command for the exact same response structure.

To see the same store participate in an ordinary search, run the following question. The reader only attaches values automatically when its existing search selected one row in one worksheet and the complete response fits the size limit. It preserves the full original search result and sources. The attachment points to those previously returned lines.

```sh
.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/census \
  --worksheet-store /tmp/the study-census-worksheets.sqlite \
  'In census25-chg.xlsx, which annual and cumulative population change numbers are printed for South Dakota?'
```

The database contains six workbooks. The four-workbook corpus in these examples exposes only its four verified workbook names. For either earlier workbook, point the program at `demo/source_context/public_census/earlier_editions` and add `--worksheet-library census` to select the intended database namespace. For another library, the namespace defaults to the selected directory name, or the parent name when the directory is called `originals` or `corpus`. A client can use only the namespace set at process launch.

## What the local read does

A cold positive lookup reads the active generation, matching row record and shared worksheet header in three SQLite operations. A repeat in the same MCP process reads two because the header is cached for its revision. A missing row also takes two. Every read tests the active generation against the selected view, verifies the returned original identity, then checks the values, printed headers, title and dated lines against citable source text. A changed generation requires a matching imported corpus and a new session. The server opens the store in query-only mode.

These counts cover logical SQLite item reads. The generic server still initializes its searchable corpus, validates its manifest and keeps source text in memory for exact quotations. A local point read count does not estimate Azure RUs or end-to-end model latency. [Storage measurements](census-worksheet-store.md)

The live stdio qualification checked 342 rows across six original files, including 4,389 non-label cells and 342 row labels. All 342 cell-response cores matched the existing source reader, including 1,020 original source ranges and each ordered header path. The six-workbook sweep used 342 active-item reads, 342 row reads and six shared-header reads. All twelve historical agent calls asking for a single workbook reproduced their previously recorded core packet hashes. The other four archived calls selected multiple workbooks. The new transport attaches separate provenance and local read counts. Qualification receipt

The two-cell South Dakota call took a median **0.159 ms** on a warm local generic MCP connection, compared with **0.093 ms** for the original cell-only server. The full reply lines were 8,242 and 6,520 bytes respectively, including MCP's text and structured representations. Process startup, initialization, tool discovery, and the first lookup took 168 ms and 128 ms. These are four alternating process starts and 80 warm measurements per server on one shared machine. The generic server validates and exposes a broader library. The demonstrated benefits here are persisted records, revision checks and reproducible evidence. The timings cover the local tool exchange.

The regression suite also runs ordinary search and an exact stored-cell read with a competing answer key in a sibling directory. A runtime access hook denies all reads and enumerations there. Both requests succeed and return the value from the original workbook.

```sh
.venv/bin/pytest -q demo/source_context/test_ask.py demo/source_context/test_stored_worksheet.py
.venv/bin/python demo/source_context/evaluation/qualify_stored_worksheet_mcp.py \
  --output /tmp/the study-census-mcp-check.json
```

The qualification constructs a temporary store when no database path is supplied. It uses real MCP stdio and the included native files. No answer-model calls or Azure requests are required.

For the same-filename replacement test, observers held both Census editions open while the original file and active store revision changed. [Concurrent replacement and rollback results](worksheet-replacement-validation.md)
