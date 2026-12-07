# One citation for a complete comparison

A row and its headers establish one price or one measurement. A claim about the highest, lowest or tied value depends on the other candidates. This reader can attach a single, revision-pinned citation to the complete set of rows matching an explicit field in an original worksheet.

For example, chickwts has ten rows with `feed="horsebean"`. Both agents received the ten individual row labels and an inventory saying that these were all ten matches. The treatment additionally offered one label for all ten rows and their headers. On an actual Sol answer it reopened the ten original weight cells, including the minimum of 108 and maximum of 227. The control answer cited only those two cells. Run the example offline from the repository root.

```sh
.venv/bin/python -m demo.table_citation_lab.native.groups.show_example
```

## Issuance

The service checks a named workbook and unambiguous flat worksheet. It requires one literal equality on a printed column and a comparison cue. It compares the value against every data row in the verified complete table. It issues the group citation for 2–12 members only when every row and the header are already visible. The identifier pins the library, original file revision, worksheet, column, literal and membership. Reopening it checks the original Office bytes and returns the printed header and the original physical cells for every member.

The benchmark used the FY2023 GSA workbook and the previously imported readxl dataset, totaling 1,789 native data rows. The FY2023 file is a separate edition from both earlier native panels. All twelve questions were new. Native membership for every offered group was independently rescanned with openpyxl. The same sources, row labels, memberships and candidate values reached both agents. The only addition was one optional group label with a short usage cue. [U.S. GSA FY2023 workbook](https://www.gsa.gov/system/files/FY2023_PerDiemMasterRatesFile.xlsx) · [Pin for the readxl workbook](../SOURCES.md) · Frozen files and questions

Nine questions qualified. Three refusal controls covered a group of 14, a singleton and a three-season search with one row deliberately withheld from both arms to simulate incomplete delivery. The first two still had complete source evidence; the last could not substantiate its minimum from the delivered evidence. No group citation was issued on any of the three controls. Original-coordinate evidence audit

## What the models did

On the nine eligible questions, both models gave the requested facts correctly in all nine answers under both conditions. The smaller model never cited the new set label. The larger model cited it on six questions, gaining one fully supported answer.

| Eligible answers | Fully supported with individual labels | Fully supported with the additional set label | Used the set label | Mean model seconds, individual → set |
| --- | ---: | ---: | ---: | ---: |
| GPT-6 Luna | 3/9 | 2/9 | 0/9 | 3.90 → 3.99 |
| GPT-6.2 Sol | 5/9 | 6/9 | 6/9 | 4.32 → 4.25 |

The additional label cost 13 input tokens per eligible question. Output averaged 43.4 → 43.9 tokens for Luna and 51.4 → 53.9 for Sol. The small observed timing differences went in opposite directions. Across all twelve, including the three identical-packet controls, supported answers changed from 4 to 2 on Luna and 6 to 7 on Sol. Correct answers changed from 11 to 10 on Luna and stayed at 11 on Sol. One loss on Luna came from a singleton control that received identical evidence in both arms. All outcomes and eligible subsets

The ten-weight example was the one additional fully supported Sol answer. The set citation occasionally appeared only on a derived claim, such as the difference between prices. A reviewer could then find all original rows in the answer's citations taken together and still find insufficient support at the separate maximum or minimum claim. The exact-line audit and the blinded claim-level review are recorded separately. This interface worked for specific answers, but nine eligible cases and opposite model behavior do not establish a general accuracy improvement. Blinded grades · Answer bindings

## Replay

```sh
.venv/bin/python -m demo.table_citation_lab.native.groups.prepare --verify
.venv/bin/python -m demo.table_citation_lab.native.run_answers both --groups --verify
.venv/bin/python -m demo.table_citation_lab.native.groups.grade
.venv/bin/python -m demo.table_citation_lab.native.verify_reviews --groups
.venv/bin/python -m demo.table_citation_lab.native.groups.report --verify
.venv/bin/pytest -q tests/test_native_table_citations_groups.py
```

The MCP server is `fli_demo.native_table_citations_groups_mcp`. Use the same `--corpus`, `--originals` and `--library-id` options as the [native row reader](../README.md). The control switch is `--individual-only`.
