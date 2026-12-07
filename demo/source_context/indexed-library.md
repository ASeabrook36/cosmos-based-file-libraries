# Search passages and bring the matching table rows

The local MCP server can recognize an explicit printed identifier in an ordinary search question. “What is the October amount for ZIP 00137?” can bring back all six matching editions, with their original row, column labels, title and declared date. The originally ranked passages stay at the front, so an exception or alternative explanation found in prose remains visible.

On worksheets with merged headers, an exact printed row name can also trigger the lookup when the question identifies the workbook, sheet, title or relevant header vocabulary. “Which storage crates are printed for New York?” qualifies on a workbook with those headers. “Who grants exceptions in New York?” leaves the search packet unchanged. The row’s native column paths identify the printed parent and child header coordinates.

## Run the demo

These commands generate a local development library of eight source workbooks and one policy document, then issue a real request through the same entry point used by the MCP server. The fixture-root path should be new.

~~~sh
.venv/bin/python demo/source_context/evaluation/check_indexed_library.py \
  --fixture-root /tmp/fli-indexed-example --output /tmp/fli-indexed-check.json
.venv/bin/python -m fli_demo.indexed_library_mcp \
  --corpus /tmp/fli-indexed-example/source-library/corpus --mode indexed --list
.venv/bin/python -m fli_demo.indexed_library_mcp \
  --corpus /tmp/fli-indexed-example/source-library/corpus --mode indexed --max-calls 1 \
  --request '[{"name":"search_passages","arguments":{"query":"What is the October amount for ZIP 00137?"}}]'
~~~

Omit `--list` and `--request` to start the read-only stdio server. `--mode passages` returns literal ranked passages and exposes one search tool. `--mode library` runs the original file-library presentation and its tools. `--mode indexed` exposes precisely the same tools as library mode and can add original source ranges on `search_passages`. Source reads and explicit tool calls use the original implementation. A representative command for a client’s `command` and `args` is the project’s absolute `.venv/bin/python` path followed by `-m fli_demo.indexed_library_mcp --corpus /absolute/library/corpus --mode indexed`. The separate [durable native identifier server](native-key-projection.md) reads an index persisted at ingestion. This general front door builds its local search structures at process startup.

## What qualifies for automatic expansion

- An identifier must be present in the index and adjacent to its named field, or an accepted ZIP/postal-code spelling. Competing literal keys, missing keys and currency mentions leave the packet unchanged. An explicit fiscal year filters on published year data. With multiple explicit fiscal years the reader includes those scopes. Without a stated fiscal year, all matching editions qualify.
- A worksheet row label must match the words in the question. “York” inside “New York” qualifies independently only when the shorter label also appears separately. An explicitly named workbook restricts the result. Qualifying header words that appear in multiple eligible sources keep the competing rows. A bare place name or an unscoped policy exception stays on passage search.
- The server delivers a complete qualifying set within eight matched rows, 32 additional original ranges and 12,000 additional serialized bytes. It preserves original line boundaries and removes overlaps against every source range already present. If the eligible set exceeds a bound, `indexedRows` gives the total and an optional existing tool call. `includedRows` counts rows supported by the completed automatic packet. It is zero on fallback even when the original ranking independently retrieved a relevant row.
- The `sources` entries retain the original filename, SHA-256, line coordinates and source text. `indexedRows` carries lookup counts and references. For merged worksheets it can also carry a workbook SHA and printed header coordinates. Source lines supply the citable values. Native worksheet title/date/header attachments are checked against the imported snapshot and coordinate-map hashes. Print-side terms such as “edition” and “fiscal year” retain their original meanings.

## Development validation

The source-only check manufactures six small dispatch tariff editions, two multilevel orchard inventory worksheets and an approval procedure. It independently reopens the original workbook cells to identify the required data, title, date and header rows. Four of six positive cases already had every required line in the original top passages. The automatic index supplied all the required lines in six of six. Both gains came from six-edition collisions: the original search gave 12 of 24 required lines and the indexed search gave 24 of 24. This diagnostic measures source delivery; a model’s use of those lines is a separate outcome. Development receipt

The two six-edition searches added 4,622 and 4,631 serialized bytes, including citations and source metadata. Four positive cases with all original lines already visible added 268–810 bytes of row and column references. All eight negative controls gave byte-identical indexed and original-library packets. A 102-row lookup returned a count and an explicit fallback with 259 additional bytes. Fourteen focused test cases also cover a packet that exceeds the byte ceiling, stale native maps on repeated requests, continued navigation from an automatically returned citation and calls through the CLI. [Test cases](../../tests/test_indexed_library_mcp.py) · [Source-only generator and verifier](evaluation/check_indexed_library.py)
