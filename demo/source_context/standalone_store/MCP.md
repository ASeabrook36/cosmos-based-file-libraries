# Read a Census worksheet through MCP

Extract the ZIP, then open a terminal in its `storage` folder. The included reader runs locally with Python 3.10 or newer and a Python SQLite build with JSON functions (SQLite 3.38 or newer). It uses the Python standard library. Keep `mcp_reader.py`, `verify_store.py`, `receipt.json`, `south-dakota.sql` and `worksheet-cells.sqlite` together.

```sh
python3 mcp_reader.py --client-config
```

Copy the generated `worksheet-cells` server entry into your MCP client's stdio server configuration. It includes the absolute paths to your Python executable and the extracted reader. Regenerate the entry if you move either. Once the client connects, it can discover one tool, `read_worksheet_cells`. Running the server command directly waits for MCP messages on standard input.

## Try a row

Ask your MCP client to look up South Dakota's annual and cumulative population changes in columns P and R of the Census Vintage 2025 change workbook. An MCP client can send these arguments.

```json
{
  "workbook": "census25-chg.xlsx",
  "row": "South Dakota",
  "columns": ["P", "R"]
}
```

The response gives the printed row label `.South Dakota` at A52, the workbook title and its January 2026 release. It returns physical cells, underlying stored values and ordered header ranges. The scoped reference for the data is `census25-chg.xlsx.md:L52`.

| Cell | Value | Period printed above “Number” |
|---|---:|---|
| P52 | 7,984 | July 1, 2024 to July 1, 2025 |
| R52 | 48,438 | April 1, 2020 to July 1, 2025 |

The workbook's own punctuation and spacing are preserved in the tool response. To explore another place or vintage, use one exact filename from the tool's workbook enum and its geographic row name. Matching ignores case, punctuation and differences in spacing. Omit `columns` for every data column in physical order. To select particular cells, provide the uppercase physical column letters in the order you want. You can request the row-label column explicitly. A missing name returns zero matching rows and an empty cell list. The tool rejects partial workbook names, multiple workbook scopes and nonexistent columns.

## What the reader serves

The SQLite file contains six fixed Census worksheets. At startup the reader runs the packaged export verification. It opens SQLite in immutable read-only mode and consults the workbook's active revision, shared header and keyed row on each successful call. The response identifies the source workbook, worksheet, workbook checksum, projected-source checksum and revision. Title and release entries include their printed coordinates. Individual values carry the physical cell, header path, header ranges and source-line citation. The ZIP holds the stored evidence. The cited projected worksheets and original XLSX files live in the source corpus.

The portable server supports these exact lookups. The separate repository demo supports importing other libraries, passage search and automatic row selection. The client can display this tool's source results directly. A model-backed MCP client has its own provider and billing settings.

To verify the extracted database separately, run `python3 verify_store.py --verify`. The adjacent README includes the SQL example and optional verification against the six original workbooks.
