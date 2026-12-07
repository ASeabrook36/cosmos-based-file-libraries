# Cite a cell and its date headers from a file folder

Run these commands from the repository root after setting up the project environment. The launcher imports the original files into a temporary local library for the session. It makes no model or Azure calls.

```sh
folder=demo/source_context/cell_citation_transfer/originals
question='How many accepted trays did Bronze Fin record on April 12, 2026?'
.venv/bin/python demo/source_context/ask_cells.py "$folder" "$question"
```

Find `F10 = 36` for Bronze Fin. The date and measure appear beside the number. An adjacent `[cell-…]` citation identifies the workbook, worksheet, value, row label and exact printed header cells. The question also admits a search candidate for rework trays with its own label and citation. The person or agent answering chooses the measure requested. Add `--json` for the complete reader packet. To expand a citation at the terminal, rerun the same question and pass its full token, including the brackets.

```sh
.venv/bin/python demo/source_context/ask_cells.py "$folder" "$question" --resolve '[cell-…]'
```

To try a publisher's original workbook, point the same command at the included U.S. Census Bureau files.

```sh
.venv/bin/python demo/source_context/ask_cells.py demo/source_context/public_census/earlier_editions/originals \
  'What July 1, 2021 resident population does the Census Bureau give for Maine in its 2022 estimates workbook?'
```

The Vintage 2022 estimates workbook has **1,377,238** at `D29`. Its citation resolves to the Maine row, the merged July 1 population heading and the year above column D. [Original workbooks and publisher links](public_census/earlier_editions/README.md)

## Connect a local MCP client

```sh
.venv/bin/python demo/source_context/ask_cells.py "$folder" --client-config
```

Copy the emitted `workbook-citations` entry into your MCP client. Send the question to `search_passages` as `{"query":"…"}`. A dated value with a `citation` field can be cited directly in the answer. Send its token to `resolve_cell_citation` as `{"citation":"[cell-…]"}` in the same server session to inspect the original coordinates, printed words and source ranges. The client chooses its answer model separately.

## Use your own files

Replace `$folder` with your original-file directory. The importer accepts supported Markdown, Word and Excel files directly inside it. Verified cell citations are available for single-table worksheets with explicit header rows and a row-label column, such as a sheet whose layout note says “Row headers in column A and column headers in rows 3 through 4.” A dated question needs a supported date or interval and a matching row label. Other supported files and queries can still return original passages and their line citations. The existing importer identifies unsupported file entries or layouts. [Supported Office layouts](native-office.md)

For an already imported library, use its root or `corpus/`. When the originals are stored separately, supply their directory. A library with the native files in its own `originals/` folder finds them automatically. If the native file is missing, the reader can still show dated hints and original line ranges. If a supplied native file has changed, verification stops the request. Reimport changed originals to use their new revision.

```sh
.venv/bin/python demo/source_context/ask_cells.py /path/to/published-library "$question" --originals /path/to/native-files
.venv/bin/pytest -q tests/test_ask_cells_cli.py
```
