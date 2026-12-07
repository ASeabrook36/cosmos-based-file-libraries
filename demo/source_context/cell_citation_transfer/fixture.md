# The workbook citation test set

The three workbooks were written for this experiment. Each records a different kind of observation. Kilns count accepted and rework trays. Seed collections count shelved and quarantined packets. Harbour berths track loading and unloading minutes. Repeated column names sit under competing observation dates and printed change intervals. The seed ledger adds a third header level and the harbour ledger places its row key in column B.

Each workbook has six questions. Fifteen questions have answers, including seven that require two facts. Three ask for dates absent from the relevant sheet. The 22 positive facts include signed changes and zero values. The questions and primary answer key were frozen before inspecting either reader's responses. Only the source snapshots, coordinate maps and native workbooks belong in the serving library. The questions, grading keys and verification receipts live separately in `evaluation/`.

[Original workbooks](originals) · [Questions](evaluation/questions.json) · [Frozen source and case hashes](evaluation/manifest.json)

The physical key identifies the workbook, sheet, value cell, row-label cell and every parent and leaf heading for each answer. For an absent date it records the complete set of printed column headings. A separate verifier reads the original ZIP and Office XML, decodes cell values and merged ranges and checks 1,112 source cells, 99 source lines and 52 ordered heading references across the positive cases. It also checks all three absent dates against the printed dates. The verification uses the standard library independently of the projection and retrieval code. [Physical key](evaluation/physical-targets.json) · [Verification receipt](evaluation/native-xml-audit.json)

For eight signed changes, arithmetic on two correctly dated observations is also sufficient. A second grading key records the start and end cells. The endpoint verifier checks the row, unit, headings, dates and signed subtraction against the native sources. [Endpoint alternatives](evaluation/endpoint-alternatives.json)

## Reproduce the sources and independent checks

Run from the repository root with the project environment installed. The builder takes an empty or new output directory. The two audits can run against either the rebuilt set or the checked-in set.

```sh
study=demo/source_context/cell_citation_transfer
scratch=$(mktemp -d)
.venv/bin/python "$study/build_fixture.py" --destination "$scratch"
python3 -I -S "$study/verify_originals.py" --library "$scratch" --output "$scratch/native-audit.json"
python3 -S "$study/verify_endpoints.py" --library "$scratch" --output "$scratch/endpoint-alternatives.json"
cmp "$scratch/native-audit.json" "$study/evaluation/native-xml-audit.json"
cmp "$scratch/endpoint-alternatives.json" "$study/evaluation/endpoint-alternatives.json"
```

The workbook binaries, source snapshots, all importer maps and four primary evaluation files reproduce byte for byte. These are purpose-built single-sheet ledgers with declared row-label columns and header bands. The outcomes apply to this layout and question mix.
