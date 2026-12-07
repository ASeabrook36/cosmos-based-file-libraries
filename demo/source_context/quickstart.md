# Ask a local file library

Run the following from the repository root. The demo uses the existing project environment. On a fresh checkout, use Python 3.12 or later and run `sh scripts/dev setup` once. The search runs locally and makes no model or Azure calls.

## Try an included library

```sh
.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/native-travel \
  'Which place and October lodging amount are listed for ZIP 01840 in FY2026?'
```

The matching row in the published FY2026 sample reads **Andover, 137** under the original `Name` and `Oct` headers. Compare `[zip26.xlsx.md:L3-L3]` with `Zip Code!A313:T313` in the original workbook. The header is `Zip Code!A1:T1`. A published sample can omit native rows. This command reports the sample size for both ZIP worksheets.

The **Structure-aware search** section shows matched rows and any additional evidence. **Passage search** shows the original ranked passages. Structured search returns those same passages first and can attach original titles, headers, date lines or source rows. The comparison prints both sets of evidence for you to read. Add `--json` to get both complete tool responses, source hashes and exact native locations.

## Try original files

This example reads the four original Census workbooks directly.

```sh
.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/census/originals \
  'In census24-pop.xlsx, give the July 1, 2021 resident population for New Hampshire.'
```

Open the original `NST-EST2024-POP` worksheet. The printed heading in merged cells `C3:G3` says “Population Estimate (as of July 1)”. Column `D4` identifies 2021, `D39` contains **1,387,677**, and `A68:G68` gives the December 2024 release date. The source ranges also contain the worksheet title and the geographic label in `A39`. A question that names only a place may return evidence from several workbooks.

Replace the directory with your own to try UTF-8 Markdown, Word documents with supported paragraph and table layouts, flat Excel tables, or worksheets that explicitly declare their header rows and row-label column. Each original must be a regular file directly inside that directory. Unsupported layouts produce an import error identifying the issue. The importer snapshots originals in a temporary directory for the lifetime of the command. [Supported Office layouts](native-office.md)

For repeated sessions with a large folder, import once to a new location outside the original directory. The second command verifies the published snapshots, hashes and coordinate maps against the originals. Pass the published directory to the same search command.

```sh
.venv/bin/python -m fli_demo.file_library_import /path/to/originals /path/to/new-library
.venv/bin/python -m fli_demo.file_library_import /path/to/originals /path/to/new-library --verify
.venv/bin/python demo/source_context/ask.py /path/to/new-library 'Your question here'
```

## Cite a table row with its column headers

The answer client uses Codex with ChatGPT authentication. Run it against Markdown files or the `corpus` directory of an imported library. Give it a fresh directory for the answer and receipts.

```sh
.venv/bin/python scripts/ask_file_library.py \
  --corpus demo/row_header_trial/fixture/cups/originals \
  --folder "$(mktemp -d)" 'What are the width and length of A4Plus in points?'
```

When the answer cites a recognized table row and the session received both the row and its headers, the client writes `trace.html` alongside `trace.json`. Open the HTML and click the citation in the answer to see the exact source row and its column labels. The terminal prints the HTML path. The JSON contains the answer, original tool results, model usage, the verified evidence and the time spent preparing it in `tableCitationSeconds`. Ordinary prose citations keep their original line ranges.

For supported imported Excel and Word tables, pass `--originals /path/to/originals` if the original files live outside the published library's `originals` directory. The client verifies the source files and native coordinates before displaying the physical cells. Missing source evidence, changed originals and ambiguous headers leave the original citation in the answer. For a comparison run, use a fresh receipt directory and add `--literal-citations`.

For a directory of Markdown files with flat pipe tables, this local MCP reader offers a single source citation beside each eligible row. Opening it returns the original header and row from the same library snapshot. Run the command with just the corpus argument to serve MCP over stdio.

```sh
.venv/bin/python -m fli_demo.row_header_citations_mcp --corpus demo/row_header_trial/fixture/cups/originals --search 'What are the dimensions of A4Plus?'
```

Open a clickable citation · [Reader comparison and usage](../../docs/row-header-citation-trial-20261206.md)

## Try the tested observation-year reader

The generic CLI above attaches titles, headers and release dates. Its optional SQLite tool reads selected cells by row and column. For the earlier Census holdout, a separate single-search MCP reader also placed each candidate value directly beside its physical address and enclosing year headers. The command below runs the exact Maine question from that test.

```sh
.venv/bin/python -m fli_demo.dated_worksheet_mcp \
  --corpus demo/source_context/public_census/earlier_editions/corpus --arm dated_cells \
  --explain 'What July 1, 2021 resident population does the Census Bureau give for Maine in its 2022 estimates workbook?' \
  | .venv/bin/python -m json.tool
```

Find `valuesUnderNamedYears` for `NST-EST2022-POP.xlsx.md`. It pairs `D29 = 1377238` with “Population Estimate (as of July 1)” from `C3:E3` and “2021” from `D4`. The response also shows candidates from the other edition. On both recorded attempts the smaller model answered **1,377,238**. With `--arm grid_paths`, it saw the same six original excerpts and chose the adjacent 2020 value, **1,363,557**, both times. [Original 2022 workbook](public_census/earlier_editions/originals/NST-EST2022-POP.xlsx) · Recorded answers, case E01

For live MCP, omit `--explain` and the question. Use the absolute interpreter and corpus paths in your client's stdio configuration, then call the advertised `search_passages` tool with the same question in `query`. The local reader requires no model or Azure connection.

For questions that distinguish days within the same month, try the experimental calendar-date reader. The theatre workbook records two annual changes ending in March 2024. This command highlights the March 31 interval, which gained 21 tickets, and returns its original merged headers. [Workbook and twelve date checks](period_transfer/README.md)

```sh
.venv/bin/python -m fli_demo.precise_worksheet_dates_mcp \
  --corpus demo/source_context/period_transfer/corpus \
  --explain 'For Coral Arcade, what was the change in tickets for the year ending March 31, 2024?' \
  | .venv/bin/python -m json.tool
```

## Connect an MCP client

This command prints a ready-to-copy stdio configuration with absolute paths for this checkout. Replace the example directory with your original folder or imported library.

```sh
.venv/bin/python demo/source_context/ask.py demo/source_context/libraries/native-travel --client-config
```

Paste the emitted `file-library` server entry into your client's MCP settings. A client that asks for separate fields can use the emitted `command` and each element of `args`. The server starts with `ask.py <directory> --serve`. The temporary import and search index live for the whole MCP session. For the ZIP example, ask the connected assistant the same question and inspect its `search_passages` result. It can also call `lookup_rows` with field `zip` and string value `01840`. Leading zeros matter.

The client discovers the tools supported by that library, including `open_section`, optional exact-key lookup and worksheet search. The local server itself contains no answer model. Any model use follows the connected client's own settings.

## Verify locally

```sh
.venv/bin/pytest -q demo/source_context/test_ask.py
```

The tests exercise both kinds of folder, compare the two raw search results against their underlying retrievers, launch the generated configuration over real MCP stdio, inspect native Excel and Word positions, and check read-only and invalid inputs.

## Read a persisted worksheet

The optional `--worksheet-store` connects the same CLI and MCP client configuration to a revision-bound SQLite store. In the Vintage 2025 South Dakota example, an exact read retrieves two columns both labeled “Number” and shows the different time period above each one. [Run the stored worksheet example](stored-worksheet-mcp.md)
