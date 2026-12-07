# Qualify a value with its original merged worksheet header

The frozen rule in `policy.py` decides whether a numeric cell can inherit a physically merged parent and an authored child field. Its inputs are original worksheet cells, declared merge rectangles and an original revision. It records the merge, parent, child and value addresses. `receipts.reopen_original` checks those addresses and values again from the native workbook bytes.

The rule examines only short groups with adjacent independent column headings and a repeated numeric body below a distinct child-label row. It abstains for single wide titles, missing child labels, unsupported destination types, separated regions and conflicting typed interpretations. The accompanying independent experiment documents the limits of the literal-label type screen.

From the repository root, the source-only study can be rerun with the local copies of the StatSheets v1.1.0 archive and pinned Git tree under `/private/tmp/library-public-bench`. The selected originals and all released annotations are matched through the curator's manifest. Workbook contents remain in the temporary source cache.

```sh
.venv/bin/python -m pytest -q demo/library_transfer/merged_headers/test_policy.py
.venv/bin/python -m demo.library_transfer.merged_headers.selection
.venv/bin/python -m demo.library_transfer.merged_headers.predict A
.venv/bin/python -m demo.library_transfer.merged_headers.predict B
.venv/bin/python -m demo.library_transfer.merged_headers.predict forms
.venv/bin/python -m demo.library_transfer.merged_headers.score
.venv/bin/python -m demo.library_transfer.merged_headers.conflicts
.venv/bin/python -m demo.library_transfer.merged_headers.receipts
```

The planned population and scoring contract appear in [the protocol](protocol.md). The source-side study and independent meaning audits appear in [the result](../../../records/library-transfer-20261206/merged-headers/readout.md).
