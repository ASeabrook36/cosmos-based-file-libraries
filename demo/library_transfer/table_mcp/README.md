# Calculate and inspect an original table over MCP

From the repository root, run a real mixed-file demonstration with the installed local reader and its local MiniLM encoder. A new machine can use the existing model setup and hash verification. [Local encoder setup](../README.md#run-the-demo)

```sh
.venv/bin/python -m demo.library_transfer.table_mcp.replay
```

The demo puts the unmodified readxl example workbook, the U.S. General Services Administration’s FY 2025 Word schedule, and a prose file in one temporary library. It searches across the directory. An earthquake table hit advertises its depth column and all 1,000 rows. A calculation returns **96 observations with depth at least 600**. The replay paginates the receipt and independently checks every original depth cell, including all 904 nonmatches. A Word table calculation returns **$71** for the sum of the three lunch entries at meal tiers of at least $80. The prose file offers its ordinary nearby-text reading tool. A fresh server process verifies the original receipt again. Saved stdio replay · [Original Office sources](../../table_citation_lab/native/SOURCES.md)

To expose another directory over stdio, use the separate experimental entry point. Keep the optional vector cache outside the source directory.

```sh
.venv/bin/python -m demo.library_transfer.table_mcp.service --originals /path/to/original-files --cache /tmp/library-table-demo.sqlite
```

1. Call `search_library` with a query. A hit overlapping a verified complete table adds `tableCalculations`, with its table identifier, original SHA-256 revision, source column names and number of data rows. Column indexes start at zero.
2. Call `calculate_table` with that `table`, `revision`, and a typed `expression`. For the earthquake sheet the expression is `{"op":"countRows","filters":[{"column":2,"operator":"gte","value":"600"}]}`. The reply includes the value, its interpreted expression with source column names, the number of checked and matching rows, source identity, and one receipt. Counts, exact lookups, sums, means, extrema, first/last or nth rows and two-row differences use the same bounded expression schema. The caller must choose the expression that answers the human question.
3. Call `open_calculation` with the receipt and a `limit` from 1 through 32. Continue with `nextOffset` to inspect the next original headers, matching and nonmatching rows, and operands. A page contains up to 4 KiB of serialized evidence events plus its envelope. The trace identifies Excel sheet/cell addresses, Word table/row/cell positions, or Markdown line and zero-based Unicode character offsets. The locator includes the expression and a digest of its proof and original revision. It survives a process restart at the same original path. Editing the source invalidates it.

The adapter certifies flat rectangular tables for which it can verify the whole original row inventory. It compares Excel and Word values against the original Office objects. A Markdown table needs a printed header, separator and uniform, unambiguous pipe rows outside code fences. Merged or partial tables, ambiguous headers, unsupported formatting, values too large for a bounded proof, and malformed expressions retain ordinary reading access. The source adapter marks formatted Excel numeric columns it cannot interpret. The arithmetic evaluator checks that numeric operands have compatible units. Repeating a calculation or opening its receipt never modifies a file.

In the saved workbook example the compact calculation result serialized to **233 cl100k tokens**, including the single portable receipt. The full original worksheet’s text projection was 21,744 tokens. This compares two ways of conveying the data in this example. It excludes tool schemas, the initial search and any optional proof pages. There was no agent-answer evaluation in this transport demonstration. Ingestion, search and calculation all run locally. [Typed operation implementation](../verified_table_ops/operation.py) · [Regression tests](test_tables.py)
