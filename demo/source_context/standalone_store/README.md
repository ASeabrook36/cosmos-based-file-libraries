# Two numbers for South Dakota

Run this in the extracted `storage` directory with SQLite 3.38 or later and its standard JSON functions.

```sh
sqlite3 worksheet-cells.sqlite < south-dakota.sql
```

The Census Vintage 2025 population-change workbook prints **7,984** in P52 and **48,438** in R52. Both columns are labeled **Number**. P52 measures change from July 1, 2024 to July 1, 2025. R52 measures change from April 1, 2020 to July 1, 2025. The query also prints the original South Dakota row label, the complete workbook title and its January 2026 release date. For a named-field display, run `sqlite3 -json worksheet-cells.sqlite < south-dakota.sql`.

The SQL reads three records by their composite primary keys. The active record selects the workbook revision. The row record supplies the values for the normalized name “south dakota.” The shared header supplies the full ordered header path, title and release for that same revision. The SQL includes the application's two precomputed lookup keys. It reads the numbers, labels, title and date from the database. The row cells refer to a single shared header for their source revision.

The database contains row and shared-header evidence records derived from six public Census XLSX files. It preserves the original printed markers and values. Source files, footnotes outside the stored row/header context and workbook presentation are separate. It is a local SQLite reference implementation. Its size and query plan describe this export. The SQL example has no Python dependencies and makes no network calls.

## Verify the export

The optional verifier uses only Python 3.10+ and its standard library. From the extracted directory run the command below. It checks the published file hashes, every record digest, each active generation and header reference, and the SQL output.

```sh
python3 verify_store.py --verify
```

To repeat the physical comparison against all six original worksheets, add `--originals /path/to/originals` or list multiple source directories. Each file must retain the name and SHA-256 in `receipt.json`. The build checks the native XML and merged header coordinates for every stored row before release. The statement authenticates internal consistency against the supplied receipt; preserve an independently trusted copy of that receipt when checking an untrusted archive.

Within the repository, `demo/source_context/standalone_store/build_store.py` rebuilds the database using the project environment, the six original workbooks and the native worksheet store. Two independent builds must agree byte-for-byte on the same SQLite library. SQLite versions may differ in their physical database file encoding.
