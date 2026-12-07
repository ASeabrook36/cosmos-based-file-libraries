# Historical rate-table benchmark

The three workbooks in `originals/` are the published GSA fiscal 2023, 2024 and 2025 CONUS rate files. The FY2024 file is GSA's corrected edition. Each Markdown snapshot transcribes the printed title in B1 and the complete eight-column Master table in A2:H. It preserves row order, blanks and numeric values. Typed Excel dates use ISO calendar dates. The source manifest for each year records both file hashes and the reversible worksheet-row mapping. A whitespace-only cell outside the FY2025 table has no table value. [GSA historical rate files](https://www.gsa.gov/travel/per-diem-rates/per-diem-rate-files)

For example, Markdown line 5 maps to row 3 of the original sheet, and each following line advances by one worksheet row. Markdown line 3 is the header in A2:H2. Each dated rate should be interpreted against the title, destination, season bounds and requested column. Questions concern historical published values.

The sixteen test questions were selected with a fixed seed before any rankings or answers were inspected. The answer-key builder reads the original native cells. Four questions test direct lookup, three require both rate columns, three cross a seasonal boundary, two cross an edition boundary, two ask for the standard row, and two ask for facts the files cannot establish. These targeted cases do not sample the geographic distribution of actual trips.

To regenerate a citable snapshot, run the following command from the repository root. The `--range` argument includes its header row.

```sh
.venv/bin/python -m fli_demo.workbook_source \
  demo/source_context/public_rates/originals/fy2024.xlsx --sheet Master \
  --title-cell B1 --range A2:H669 --output /tmp/fy2024.md --receipt /tmp/fy2024-source.json
```
