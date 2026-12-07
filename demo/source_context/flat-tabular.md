# Original flat worksheet rows on the first search

A field labeled **FY27 Lodging Rate** is useful only if the reader also receives the right destination row. In the 54-file library, ordinary indexed search for Milwaukee, WI returned the FY2027 master schedule’s first records. The experimental reader kept every original search passage and appended the published Milwaukee row. A separate question asked what “each ZIP workbook” lists for 33919. The reader found the value in the printed ZIP column of both requested fiscal years and returned both rows and their own headers. Development source replay

| Previously missed question | Original evidence added to the first response | Additional response bytes |
|---|---|---:|
| Milwaukee, WI, lodging on February 15, 2027 | FY2027 `Sheet1!A635:G635` lists 144 for the stated season | 906 |
| June lodging for 33919 in both workbooks | FY2026 `Zip Code!A14750:T14750` lists 139. FY2027 `Sheet1!A14750:T14750` lists 141 | 2,638 |

These two cases were used to develop the rule. The test verifies what an assistant could read before answering. The same two readers produced byte-identical packets on thirteen deliberately ambiguous, unknown or unsupported forms, including voucher 33919, $33919, a date code, two candidate numbers, a missing destination and an inconsistent edition. They also agreed on one successful ordinary adjacent ZIP lookup. [Questions and original-coordinate checks](evaluation/screen_flat_development.py)

## How evidence is selected

The `tabular` mode uses the existing `indexed` reader and the same advertised tools. A search already served by that reader passes through. For an additional lookup, the new mode verifies the native import manifest, original identity, projected text hash, worksheet coordinate map, and printed header. It matches the full normalized locality cell in a column labeled City, Destination, Locality, Municipality or Town. An independent printed field, named workbook, or fiscal-year table-row request must identify the source. A state or province explicitly qualifying the locality must agree with a printed region. The reader uses fiscal years printed in the title, headers, or fiscal-year column.

For a separated identifier, the question must identify the field or a workbook named by that field. The value must have a grammatical role such as “list for” or “entry under” and match a cell in that original column. A candidate used as a currency amount, date code, voucher or other competing identifier makes the new lookup defer. Different printed forms of the postal-code header share the lookup while preserving their individual original rows and headings.

Every accepted match carries its original row, header, native workbook coordinates, workbook digest and sheet. A seasonal tie returns every matching row so the assistant can read the date boundaries. Conflicting year scope, unsupported workbook names or more than eight matches leave the existing result in place. The same applies when the complete addition would exceed 32 source ranges or 12,000 encoded bytes. For a deliberately sampled worksheet, the new metadata gives the projected and published row counts. The rules use English wording and printed locality names. Only positive matches contribute additional evidence. The assistant interprets the returned row values.

## Local cost

Twelve fresh-process pairs per library built the indexed and tabular readers in alternating order. Each process ran the same 16 development questions in seeded order, warmed the reader once, and timed five repetitions. The table reports 960 timed warm requests per condition per library. Packet sizes sum the encoded response JSON for one pass over those 16 questions. Matched raw timings and per-question packet counts

| Library | Indexed warm search, median / p95 | Tabular warm search, median / p95 | Encoded bytes, indexed → tabular | Original target rows present, indexed → tabular |
|---|---:|---:|---:|---:|
| Five complete GSA Office files | 0.277 / 3.949 ms | 0.328 / 3.890 ms | 88,838 → 91,920 | 1/3 → 3/3 |
| Same five files among 54 library documents | 0.387 / 3.872 ms | 0.427 / 4.046 ms | 80,771 → 84,315 | 0/3 → 3/3 |

Across both libraries, 14 of the 16 questions produced identical packets between readers. The smaller library's existing passage search already returned the Milwaukee row. Adding the other 49 documents displaced it. The new reader recovered that row plus the two competing ZIP rows in the larger library. For the two affected questions there, median search time rose from 4.10 to 4.36 ms for Milwaukee and from 0.45 to 0.57 ms for the ZIP question.

Total constructor timings varied across independent processes on the shared host. The paired median increase was 6.1 ms for five documents and 55.4 ms for 54. A separate direct measurement isolated the additional work of constructing the verified native worksheet catalog and field aliases after the existing index was ready. Over 30 fresh catalog constructions, that stage took **5.24 / 6.79 ms** median/p95 on five files and **4.84 / 6.00 ms** on 54. Both catalogs held 288 normalized locality labels and 1,290 row postings from the same four native sheets. These process and packet measurements cover the development mix on this workstation. Model and network timings require a separate agent test. Isolated catalog timings

## Replay locally

The existing library builder reconstructs the 54-source corpus from the published policies, Census workbooks and the five pinned GSA originals. Use a new directory for the rebuilt library. The screen and performance benchmark run offline. [Build script](build_mixed_library.py) · [Pinned original files](libraries/native-travel/provenance/sources.json)

```sh
.venv/bin/python demo/source_context/build_mixed_library.py \
  --gsa-originals /path/to/gsa-originals --output /tmp/flat-reader-library
.venv/bin/python demo/source_context/evaluation/screen_flat_development.py \
  --corpus /tmp/flat-reader-library/corpus --output /tmp/flat-screen.json
.venv/bin/python demo/source_context/evaluation/benchmark_flat_tabular.py \
  --corpus /tmp/flat-reader-library/corpus --originals /path/to/gsa-originals \
  --output /tmp/flat-performance.json
.venv/bin/python -m fli_demo.tabular_library_mcp \
  --corpus /tmp/flat-reader-library/corpus --mode tabular --max-calls 4
```

The last command serves standard MCP over stdio. Use `--mode indexed` for the control or `--list` to print the available tools and exit. The regression tests cover competing editions, rows and regions, missing and conflicting scope, currency and unit distractors, stale source maps, sampled tables, payload bounds, the existing exact-key path and the CLI. [Reader](../../src/fli_demo/tabular_library_mcp.py) · [Native row verifier](../../src/fli_demo/flat_tabular_rows.py) · [Regression tests](../../tests/test_tabular_library_mcp.py)
