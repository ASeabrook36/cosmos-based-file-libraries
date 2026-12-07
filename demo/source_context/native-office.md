# Import original Office tables into the local retrieval library

The offline importer reads a directory of original XLSX and DOCX files. It writes one Markdown file per worksheet or Word document under the output corpus directory. Its sidecars map every published title, paragraph, header and data line to an original source SHA-256 and one-based native coordinates. The importer and its independent verifier make no model or cloud calls.

~~~sh
.venv/bin/python -m fli_demo.native_source /path/to/originals /tmp/native-library
.venv/bin/python -m fli_demo.native_source_audit /path/to/originals /tmp/native-library
~~~

The existing local MCP server can read the resulting corpus directory. Start its stdio transport from a client with the arguments shown here.

~~~sh
.venv/bin/python -m fli_demo.section_mcp --arm passages --corpus /tmp/native-library/corpus
~~~
 Each cell or paragraph remains independently addressable. For example, this command resolves a range of snapshot lines and the fourteenth native Excel column. On a Word file, use a one-based table column number.

~~~sh
.venv/bin/python -m fli_demo.native_source_audit /path/to/originals /tmp/native-library \
  --locate zip27.xlsx.md --lines 7:9 --column N
~~~

The citation output gives the original filename, hash, worksheet and cell range, or the Word table, row, cell and paragraph ordinals. Generated Markdown separators have no native address. Compressed receipts in the provenance directory store consecutive Excel row ranges and recurring type/number-format profiles. A typed date remains distinguishable from a literal string with the same spelling. A ZIP supplied as text keeps its leading zeros. An integer with a fixed-width, all-zero Excel format uses its original display width. Other numeric values use their native magnitude, with their original number format retained in the map.

## Supported input

- XLSX worksheets can start with a single printed title followed by one contiguous table, or begin directly with the column labels. A title may be offset or merged across its own row. A printed publication or effective date immediately before the header can appear as one labeled date string or a label and a separate date cell. The importer retains both publication and effectivity when the source gives both. Every column in the table needs a distinct, nonblank native text label. Data may include blank cells, text identifiers, dates, booleans, and numbers. Each worksheet receives its own snapshot, including hidden sheets. Hidden rows and columns are retained with their native visibility flags.
- A native Excel Table declaration or worksheet filter can identify the header of an entirely textual worksheet. With neither declaration, the importer requires a typed data field to distinguish the first line from ordinary text. A supported Excel Table’s declared range and column labels must match its cells.
- Word paragraphs retain their original order. Authored heading levels, standard Heading styles and the Word Title style produce Markdown heading levels. An unstyled introductory line remains a paragraph. Each flat Word table needs one distinctive label per column and an explicitly repeated first row or a consistent numeric/date data column beneath a textual label. Multiline fields and multi-paragraph cells remain reversible through escaped delimiters and native paragraph ordinals.
- Formula/error cells, ambiguous headers, footers embedded in tabular data, blank dividers between tables on one sheet, merged body cells, attached objects, external links, substantive notes, separate header/footer stories and unsupported Word structures produce an error with the source filename. Input validation runs across a whole source even when publishing selected rows. Use an empty destination path. The importer stages and publishes one complete output directory and refuses to overwrite an existing library.

## Complete and sampled libraries

The default imports every data row. A selection JSON can reduce a particular workbook and sheet to explicitly chosen, one-based original data rows. Titles, headers, order and physical row coordinates stay intact. Omitted worksheets are imported completely. Each receipt records the available and selected row counts.

~~~json
{"zip27.xlsx": {"Sheet1": [2, 3, 471]}}
~~~

~~~sh
.venv/bin/python -m fli_demo.native_source /path/to/originals /tmp/native-sample \
  --selection /path/to/selection.json
~~~

The [GSA native travel benchmark](libraries/native-travel/README.md) includes the five-source challenge set, all original file hashes and a verified replay command. Its full run audited 1,704,071 Excel cells and 36 Word table cells plus all 40 Word paragraphs. The model-facing sample retained both complete master schedules and the entire Word document, plus 85 ZIP rows per edition. A single warm-cache run on an arm64 Mac imported the complete five-file input in 14.12 seconds, then independently audited it in 13.41 seconds. The snapshots occupied 12,053,643 bytes and their compressed coordinate maps occupied 45,500 bytes. These are local ingestion and replay timings. [Timing record](libraries/native-travel/provenance/import-performance.json)

The original files retain layout, complete styling, and other source-package properties.
