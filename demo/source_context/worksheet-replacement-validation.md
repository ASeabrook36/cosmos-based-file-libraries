# When a worksheet is replaced under the same filename

Two local runs swapped the actual Vintage 2023 and Vintage 2025 Census change workbooks under the single filename `population-change.xlsx`. Across **988 real MCP calls**, 290 responses returned the verified 2023 edition, 203 returned the verified 2025 edition, and 495 explicitly rejected a stale revision. No response mixed generations. The workload deliberately provoked stale reads. Its rejection fraction depends on the test schedule. Full receipt

| What the reader sees at South Dakota, physical row 52 | Vintage 2023 | Vintage 2025 |
| --- | --- | --- |
| Worksheet | `NST-EST2023-CHG` | `NST-EST2025-CHG` |
| `P52` | 29, national rank for annual numerical change | 7,984, annual numerical population change |
| `R52` | 21, national rank for cumulative numerical change | 48,438, cumulative numerical population change |
| Printed release date | December 2023 | January 2026 |

The test issued 494 exact cell calls and 494 ordinary named-row searches. Every success matched the independently opened original workbook’s values and ordered header paths, original hash, worksheet, printed title, release date, projected source hash and exact cited text. Every stale response returned the explicit revision error with no source payload. Two editions can cite the same `population-change.xlsx.md:L52` while reporting different facts. The workbook and view hashes distinguish them.

Each run kept four independent MCP processes open, two pinned to each edition. Fifteen further processes opened the live folder at specific stages. Six successful publications alternated the active generation in both directions, some replacing the original file first and others publishing the store first. The test held each write transaction immediately before its active-pointer update, put four readers into concurrent exact and natural searches, and checked the stable states on both sides of commit. The two runs produced identical pre-commit, post-commit and rollback checks. The split of successful and rejected calls racing the commit varied with scheduling.

## Failure and recovery

- **The writer aborted after staging all 58 new items.** A scratch-only SQLite trigger failed the final pointer write. The previous 59 item identities and verified body hashes remained identical. The old view continued to serve. The subsequent successful publication added the 58 items. A separate writer using an outdated expected generation was also rejected with the stored contents intact.
- **The source file changed again before commit.** The writer had already staged the 2025 bytes when the test atomically replaced the live file with 2023 bytes. A fresh client read the verified 2023 view before commit. After the 2025 store publication, a fresh client on the still-2023 file received the stale error on both types of read. Once the file and store agreed on 2025, both reads returned the 2025 evidence.

The experiment used the existing importer, publisher, SQLite store and MCP server in two isolated temporary directories. The failure injection and transaction barrier existed only in the test harness. Run it from the repository root. Each execution creates its own scratch sources, launches the independent stdio processes and writes an evidence receipt.

```sh
.venv/bin/python demo/source_context/evaluation/qualify_worksheet_replacement.py \
  --output /tmp/census-worksheet-replacement-check.json
```

[Validation program](evaluation/qualify_worksheet_replacement.py) · [Single-query demo and source coordinates](stored-worksheet-mcp.md)
