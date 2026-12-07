# Running the local file-library demo

Open the offline comparison in a browser. It contains recorded assistant answers, their searches, the original source lines and the supporting worksheet or Word coordinates where available. Each library has a method-by-method scorecard. “Show a correction” and “Show a regression” move between questions where the two selected methods changed the outcome. Changing the selected model or attempt keeps the same question.

To try a new question on your own local files, run the one-command reader. It compares both searches and can serve the same library over MCP. [Point the demo at a folder](quickstart.md)

For an offline database example, open `storage` in the demo ZIP and run `sqlite3 worksheet-cells.sqlite < south-dakota.sql`. Both South Dakota cells are labeled “Number.” Their shared headers identify **7,984** as the July 2024–July 2025 gain and **48,438** as the gain since April 2020. [SQLite walkthrough](standalone_store/README.md) · Download the demo ZIP

The ZIP also includes a portable MCP server for exact row-and-column questions on its six Census workbooks. After extracting it, run `python3 storage/mcp_reader.py --client-config` to connect a local agent. [Portable MCP instructions](standalone_store/MCP.md)

## Three minutes with the study

The newest four-workbook challenge has a quick example. The FY2022 master lists two January lodging rates for Rochester. The passage reader missed both rows. The row-aware reader found Minnesota at **$133** and New York at **$114**, on both attempts for each model. Compare the actual answers and original cells

1. Open the Census example. The question asks how many people South Dakota gained in one year and since the April 2020 base. Passage search misses the state row. With the named row and its merged column headings, the smaller assistant reports **7,984** and **48,438**. Click the cited row to see the native worksheet coordinates, then the headings to see how the two periods differ. Open the two answers
2. Open the exact-key example. Both local-library configurations answer the same question correctly. The first makes a second lookup. The indexed configuration returns the matching rows, including the original column labels, on its opening search. Expand the two tool traces to compare. See automatic row selection
3. Try a counterexample. MR7 occurs in two fields. With passages alone, the smaller assistant finds the crosswalk identifying *Marrow Reed* and *Meter Rack 7*. With headings attached, it stops after one search and gives the wrong station. Open the policy regression

For a quick executable example, run the command below. ZIP 02554 has two FY2026 rows. The Meals column gives **92** for Nantucket County and **80** for Plymouth County. View the original answer and sources

## Point an MCP client at a library

Use the project Python environment from the repository root. The following command makes a local request without invoking a model or contacting a service.

```sh
.venv/bin/python -m fli_demo.file_library_mcp \
  --corpus demo/source_context/libraries/zip-collisions/corpus \
  --request '[{"name":"lookup_rows","arguments":{"field":"Zip","value":"02554","fiscal_year":2026}}]'
```

To enable the tested automatic row selection on the opening search, use the indexed front door. It exposes the same optional navigation tools and can add bounded original row matches immediately. The sample request below runs without a model.

~~~sh
.venv/bin/python -m fli_demo.indexed_library_mcp \
  --corpus demo/source_context/libraries/zip-collisions/corpus --mode indexed \
  --request '[{"name":"search_passages","arguments":{"query":"What FY2026 Meals figures are printed for ZIP 02554?"}}]'
~~~

For an MCP client, use the absolute path to the project's Python interpreter as its command and pass the following arguments. Replace the final path with the absolute path to the library's corpus directory.

```text
-m fli_demo.file_library_mcp --corpus /absolute/path/to/library/corpus
```

The local server reads UTF-8 Markdown source snapshots. It can return the authored title, table labels or a source-local edition/date with a search. An agent can copy a delivered citation to open its section or inspect the register entries governing it. Where the library exposes supported data, the same server offers exact identifier lookup, worksheet search with multilevel column labels, or time conversion from certified IANA release rows. `--list` shows the actual tools offered for a particular library. `--max-calls` optionally bounds successful calls for a session.

The following command makes a real, metered Codex request using ChatGPT authentication and the local server. Supply a fresh receipt directory. The log records the original MCP traffic, final answer, elapsed time and model-reported tokens.

```sh
.venv/bin/python scripts/ask_file_library.py \
  --corpus demo/source_context/libraries/zip-collisions/corpus \
  --model gpt-6-luna --folder "$(mktemp -d)" \
  'For FY2026, what Meals amounts does this library show for ZIP 02554 if the county is unknown?'
```

The answer client automatically prepares clickable citations for eligible table rows. Open the reported HTML file to see the row and its verified source headers together. The same answer and evidence are recorded in `trace.json`. [Table citation example and options](quickstart.md#cite-a-table-row-with-its-column-headers)

## Native files, storage and experiments

The [Office importer](native-office.md) preserves worksheet and Word coordinates for its supported layouts. For sheets with merged multilevel column labels, run the separate grid importer once per original workbook. It accepts a printed worksheet accessibility declaration or an explicitly supplied header band and row-key column. The four complete Census workbooks are packaged with their snapshots.

```sh
worksheet_library=$(mktemp -d)
.venv/bin/python -m fli_demo.worksheet_grid \
  demo/source_context/libraries/census/originals/census25-chg.xlsx "$worksheet_library"
.venv/bin/python -m fli_demo.worksheet_grid_mcp --corpus "$worksheet_library/corpus" \
  --explain 'Give the annual and cumulative change for South Dakota.'
```

The [durable local projection](projection.md) shows how to store source coordinates and revision-bound relationships, bind a ranked hit, and invalidate citations after replacement. The [primary study protocol](protocol.md), [worksheet protocol](merged-headers-protocol.md), [exact identifier protocol](exact-lookup-protocol.md) and [agent navigation protocol](native-depth-protocol.md) explain which documents and questions were fresh for each comparison.

## Import a folder of original files

Place your Markdown, single-sheet Excel and supported Word files in one input folder. Choose a new output directory for the generation. The importer writes citable text and physical coordinate maps, and verifies both against the originals. The accepted Office layouts and current limits are listed in the [native file guide](native-office.md).

```sh
.venv/bin/python -m fli_demo.file_library_import /path/to/originals /path/to/new-library
.venv/bin/python -m fli_demo.file_library_import /path/to/originals /path/to/new-library --verify
.venv/bin/python -m fli_demo.file_library_mcp --corpus /path/to/new-library/corpus --list
```

To reproduce the 54-file study, obtain the five pinned GSA originals and invoke the same importer on the combined collection. The first command supports an offline verification when the files already exist. Add `--download` to fetch missing originals from GSA. The other four Office files and all 45 policy documents are in this repository.

```sh
.venv/bin/python demo/source_context/libraries/native-travel/provenance/verify_sources.py --originals /path/to/gsa
.venv/bin/python demo/source_context/build_mixed_library.py --gsa-originals /path/to/gsa --output /path/to/new-library
```

The initial build took 12.7 seconds. An independent second build reproduced the manifest byte for byte. The corpus and coordinate maps occupy 12.4 MB together. Import receipt

For a persistent exact-key store, use the [one-command native MCP demonstration](native-key-projection.md). It imports native evidence into a local store, starts a fresh client, discovers the lookup tool and returns the original cells for ZIP 01840. [Results and design for the study](../../docs/automatic-source-context-20261203.md)
