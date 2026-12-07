# Reading an original workbook with empty sheets

The optional read-only intake recovered **one of two** original UCI workbooks that the frozen importer rejected. The Energy Efficiency workbook contains 768 data rows on Φύλλο1 and two verifiably blank sheets. The Immunotherapy workbook contains a VML drawing relationship, so it remains unsupported. Both files in [originals](originals) are byte-identical to the publisher's ZIP members. [Energy Efficiency source](https://archive.ics.uci.edu/static/public/242/energy+efficiency.zip) · [Immunotherapy source](https://archive.ics.uci.edu/static/public/428/immunotherapy+dataset.zip)

| Original | Frozen importer | Optional physical-cell reader |
|---|---|---|
| ENB2012_data.xlsx | Stopped at Φύλλο2 because it has no header | Qualified Φύλλο1 and recorded Φύλλο2 and Φύλλο3 by original sheet name, package part, visibility and digest |
| Immunotherapy.xlsx | Rejected the VML drawing relationship | Rejected the original drawing relationship |

The reader opens the original XLSX and reuses the existing flat-table geometry checks. To certify a blank sheet it requires an empty original `sheetData`, a small XML part with only recognized blank-sheet layout metadata, and no sheet relationship part. An empty-sheet dimension hint alone cannot certify absence. Defined names, print ranges, external relationships, or unrecognized package structures are outside this reader's scope. Empty-looking sheets carrying a chart, comment, styled cell, formula, merge, validation, conditional format, hyperlink or footer were exercised as negative cases. This standalone operation issues physical cell/header receipts. It does not publish a Markdown library or change existing search behavior.

From the repository root, inspect an original and then open a cell using its revision digest.

```sh
.venv/bin/python -m fli_demo.table_intake demo/table_citation_lab/intake/originals/ENB2012_data.xlsx
.venv/bin/python -m fli_demo.table_intake demo/table_citation_lab/intake/originals/ENB2012_data.xlsx \
  --sheet Φύλλο1 --cell I2 --sha256 0089fcffc1415e41e2ff63730cca5280efe54fc43d722dfde1b0aaa808e35dc4
```

The original header **Φύλλο1!I1** reads **Y1**. The corresponding source value at **I2** is **15.55**, numeric, with Excel format `0.00`. The receipt includes the underlying OOXML scalar and its type. That detail matters for 182 cells whose numeric spelling changes in the workbook parser. For example, I13 normalizes to `18.31`, and its original stored token is `18.309999999999999`.

The independent audit used ZIP relationships and XML from the original, reopened all 7,680 data cells with their physical headers, and checked all numeric scalars and Excel number formats. It also counted 5,316 value-free cell records on the populated sheet. All 129 frozen reader files retained their original digests. The two rejected originals remain outside the scored model panels. Audit receipts

```sh
.venv/bin/python demo/table_citation_lab/intake/verify.py --verify
.venv/bin/python -m pytest -q tests/test_table_intake.py
```
