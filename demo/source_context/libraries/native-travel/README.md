# Five native GSA travel files

This holdout contains 26 questions and 40 independently checked facts from five official U.S. General Services Administration files. The separately built FY2023–FY2025 master-rate study shares no source workbook with this one. The five originals cover two FY2026/FY2027 master editions, their ZIP matrices, and one Word meal allocation table labeled FY2025 by the document. GSA’s download page labels that Word download “FY25-present.” Each cross-file meal question asks for a separate lookup in the FY2025-labeled table. [GSA download page](https://www.gsa.gov/travel/per-diem-rates/per-diem-rate-files)

Each corpus file is a direct, line-citable projection of a native file. Both master tables and the Word document are complete. The benchmark contains all ZIP rows for 81 deterministically selected shared ZIP identifiers (85 rows per edition), with neighboring ZIPs and duplicated locality assignments retained. The source-wide replay audited 42,358 data rows per ZIP edition. Eight answerable questions require two files. Three compare ZIP editions, three combine ZIP Meals with the Word table, and two join a ZIP to a master-table season. Three ask for information absent from the full five sources. All 12 fiscal month columns are exercised by at least one question. The cases form a designed challenge set.

The source directory includes literal five-digit ZIP strings, master tables with and without destination IDs, rows with season dates and an all-year standard rate, and a Word table with mid-cell paragraph breaks. The ZIP matrices have no document title. The FY2025 label at the start of the Word file is a normal body paragraph. A native Word repeat-on-next-page property is set on several rows of currency amounts. The importer retains their literal values and repeat flags.

The source download URLs, exact original byte hashes, compressed line-to-cell/paragraph maps, sampling plan, native row selections and the full/sample replay counts are in provenance. Gold evidence quotes the exact snapshot line. Native table and Word coordinates use one-based indexing. A reviewer independently compared every question and rubric with all five complete *sampled* snapshots before the evaluation, with 26 of 26 marked OK. A separate audit compared every projected cell and paragraph with its original Office file.

## Replay from the original files

From the repository root, use the project's Python environment. This command downloads any missing originals from the five pinned GSA URLs, verifies their byte hashes, regenerates the sampled library, and compares all eligible native cells and author-defined gold evidence with the published snapshots. It only contacts GSA when explicitly given the download flag.

~~~sh
.venv/bin/python demo/source_context/libraries/native-travel/provenance/verify_sources.py \
  --originals /tmp/fli-gsa-originals --download
~~~

Supply an existing original-file directory and omit the download flag to replay fully offline. Add the full flag to rebuild and verify both complete ZIP matrices, both master tables, and the entire Word document. The importer’s [supported native layouts and citation commands](../../native-office.md) also work with other flat native source libraries. The underlying GSA files are referenced by their publisher URLs and pinned hashes in [sources.json](provenance/sources.json).

The source-only allocation, retained native ZIP row numbers and counts for each stratum are available in [sampling.md](provenance/sampling.md), [selection.json](provenance/selection.json) and [targets.json](provenance/targets.json). Every answer has one-based physical source coordinates in [native-key.json](provenance/native-key.json). The [sample audit](provenance/sample-audit.json) and [complete audit](provenance/full-audit.json) report the distinct source and projected row counts. All monetary answers are facts about these specified records.
