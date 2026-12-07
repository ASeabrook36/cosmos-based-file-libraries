# Ask a question about a complete source table

The local demo opens an original table by its study handle. An agent can request a constrained calculation on all original rows, then inspect the exact cells behind the result. Finding the right file in a mixed library is a separate retrieval step. The serving process only needs the original table and a local interpreter.

In the original **1956 Winter Olympics** table, the human question was “who had the most silver medals?” Both native callers asked for the nation with the highest value in the silver column. The original column positions start at zero. The following example replays that decision using the real MCP server and then opens its receipt. Run it from the repository root.

```sh
.venv/bin/python -m demo.library_transfer.native_table_ops.demo_server 48687f53b0289402 <<'JSONRPC'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"table-demo","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"describe_table","arguments":{}}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"calculate_table","arguments":{"expression":{"op":"argmax","column":1,"orderBy":3,"filters":[]}}}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"open_calculation_receipt","arguments":{"receipt":"167414c03a50143a","offset":0}}}
JSONRPC
```

The table description returns the zero-based column indices, original headers and a sample. The calculation returns **Sweden**, the column names, and the receipt handle. Opening the receipt returns the source revision hash, the expression, the original cell coordinates and values, and which rows were inspected. Large receipts can be paged in the same session using the returned `nextOffset`. A reader can inspect the executed expression as well as its inputs. A complete receipt can establish that every row was checked, including when the model chose the wrong column or filter for the question.

The paired study compares ordinary passage-and-neighbor reading, executing the model's chosen calculation on the cells visible in those passages, and executing the identical calculation on the complete table. All readers have the same cumulative source allowance. The experiment supplied the operation schema and a bounded preview in the initial model prompt, then dispatched the model's selected arguments to the service. This demo also advertises the typed argument variants through MCP `tools/list` and exposes column discovery through `describe_table`. The grading records distinguish matching the published value from supplying valid evidence. Run the local service and accounting checks with `.venv/bin/python -m pytest -q demo/library_transfer/native_table_ops/test_service.py`. [Study protocol](protocol.md) · [Original selection and source records](../../../records/library-transfer-20261206/native-table-operations/)
