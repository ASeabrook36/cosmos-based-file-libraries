# Store the worksheet header once

In the 2025 Census change workbook, South Dakota's row contains **7,984** in `P52` and **48,438** in `R52`. Both columns are labeled **Number**. The parent heading for P says the change covers one year. The parent for R says it covers the full period from the April 2020 base. A row can carry the cell values once and point to an immutable worksheet record that supplies these headings. [Original workbook](libraries/census/originals/census25-chg.xlsx) · Actual row, header and reconstructed evidence

Across six complete public workbooks, sharing the worksheet header reduced the serialized projection from **659,092 to 199,389 bytes**, a **69.75%** reduction. Both layouts produced identical original evidence for every one of 342 rows and 4,731 cell positions after reopening the stores. The model would receive the same answer evidence from either design. Exhaustive original-cell verification

| Stored or read | Headers inline on each cell | Shared worksheet header |
|---|---:|---:|
| Serialized JSON item bytes | 659,092 | 199,389 |
| Stored items | 348 | 354 |
| Largest JSON row item | 2,982 bytes | 658 bytes |
| Compacted local SQLite file | 1,597,440 bytes | 364,544 bytes |
| Point reads on a hit, header cache cold | 2 | 3 |
| Point reads on a hit, header cache warm | 2 | 2 |
| Point reads on a miss | 2 | 2 |
| Average source-item bytes read per warm request | 2,159 | 962 |

Both layouts keep the full six original XLSX files (111,724 bytes) and their citable text projections (82,040 bytes) separately. Including those common bytes gives **852,856 versus 393,153 bytes**, a 53.90% reduction. The SQLite file measurements include local pages, digests and keys. The experiment makes no estimate of Azure billing or cloud latency.

## Two records from South Dakota

The shared row stores its physical row number and the original values in worksheet column order. The following excerpts copy recorded JSON fields. The full items also carry their partition and revision identities. The row’s `headerId` matches the second item's `id`. Recorded items

```json
{
  "kind": "rows",
  "key": "south dakota",
  "headerId": "headers:5d9fbc9df5458df396ada93eb7a8a34c8fd589be5a5bb3cbe5d5f0758bd20343",
  "rows": [[52, [".South Dakota", "886656", "887808", "896303", "909156", "917739", "927110", "935094", "46", "46", "46", "46", "46", "46", "46", "7984", "0.8611707348642555", "48438", "5.462998051104375", "34", "12", "33", "13"]]]
}
```

```json
{
  "kind": "headers",
  "id": "headers:5d9fbc9df5458df396ada93eb7a8a34c8fd589be5a5bb3cbe5d5f0758bd20343",
  "columns": {"P": ["P3:Q4", "P5"], "R": ["R3:S4", "R5"]},
  "labels": {
    "P3:Q4": "Change, July 1, 2024 to July 1,2025", "P5": "Number",
    "R3:S4": "Change, April 1, 2020 to July 1,2025", "R5": "Number"
  }
}
```

The reader first checks the active pointer for the library and workbook. It then reads the row by a deterministic key derived from the revision and normalized label. The shared design reads the header once per cached revision. Row and header references include the same revision identity, derived from the original and projected source digests, worksheet identity and schema. The active pointer changes atomically when new items are ready. The eight-entry header cache uses the partition and immutable header identity. Previously read headers cannot silently relabel a newer worksheet. [Store implementation](../../src/fli_demo/worksheet_store.py)

The inline comparison stores each original `(range, text)` header path alongside every cell value. It stores the sheet title and release date once per row-key item. The shared design stores the title, release date, ordered column paths and distinct printed header anchors in one item per worksheet revision. Both preserve all matching physical rows for a repeated label and key only exact normalized names. Among these six workbooks, 57 lookup labels recur across editions. The source rows contained 73 printed `(X)` or dash markers and zero physical body blanks. Separate original-workbook regression cases exercise true blanks, zero, duplicate exact keys, and `Count` under two different parent headers. [Regression cases](../../tests/test_worksheet_store.py)

The size comparison stores one revision per workbook. The prototype retains older immutable items when a workbook is replaced, so such revisions add storage until a retention policy removes them. Each item has a local 64 KiB ceiling. A group of duplicate rows or a very wide header exceeding that ceiling aborts publication and keeps the prior revision readable. All measured items fit, with a maximum shared header of 1,894 bytes.

## Local read latency

The fixed 48-request workload asks for the same seven published labels and one unknown label in each workbook. Both layouts run the same requests in alternating order on a shared workstation with a warm operating-system file cache. The elapsed time for the fresh-process subset also includes Python startup, CLI JSON output and process exit. [Benchmark and workload](evaluation/benchmark_worksheet_store.py)

| Condition | Requests per layout | Inline median / p95 | Shared median / p95 |
|---|---:|---:|---:|
| Open and close a fresh SQLite reader for each request | 288 | 0.129 / 0.251 ms | 0.138 / 0.262 ms |
| Keep connection open, disable header cache | 864 | 0.042 / 0.077 ms | 0.045 / 0.081 ms |
| Keep connection and revision headers warm | 864 | 0.040 / 0.056 ms | 0.030 / 0.040 ms |
| Fresh CLI process, South Dakota and unknown key in each workbook | 12 | 167.6 / 187.6 ms | 165.3 / 175.8 ms |

The extra cold point read is the shared design's main tradeoff. On a cold hit with a known workbook, the caller reads the active pointer, matching row and header. With the header cached, it reads the pointer and row. The warm average includes misses. The local configuration read when a connection opens is common to both layouts and sits outside the item-read count. The CLI timing includes that work. These measurements concern a known workbook and exact row label. Finding the workbook or resolving ambiguous user wording is a separate retrieval step.

## Run the example

From the repository root, build the shared layout from the included original, then ask for the two change columns. The result includes the original workbook digest, row citation, title, release date, physical cell addresses and complete merged header paths.

```sh
.venv/bin/python -m fli_demo.worksheet_store build /tmp/census-shared.sqlite \
  demo/source_context/libraries/census/originals/census25-chg.xlsx --layout shared
.venv/bin/python -m fli_demo.worksheet_store get /tmp/census-shared.sqlite \
  census25-chg.xlsx 'South Dakota' --column P --column R
```

To recreate the full qualification, choose a new working directory for the two measured SQLite files. The command verifies every row against the original workbooks and checks the returned evidence throughout the timing workload.

```sh
.venv/bin/python demo/source_context/evaluation/benchmark_worksheet_store.py \
  --workdir /tmp/census-layout-comparison --output /tmp/census-layout-comparison.json
.venv/bin/pytest -q tests/test_worksheet_store.py
```
