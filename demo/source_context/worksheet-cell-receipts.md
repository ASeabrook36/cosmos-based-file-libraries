# Citing a Census worksheet cell

Arizona ranked eighth for annual percentage growth in the 2025 change workbook. The printed value is `8` in U13. Three native headers give it meaning in order — national ranking, July 2024 to July 2025 change, and percent. V13 is also a rank on the same printed row and belongs to a different interval. An ordinary row citation can point to both. The optional cell citation carries U13, its exact header path, its native row label, the printed title and release, and verification hashes for the file and snapshot.

The reader can explicitly place `[cell-b9b0171c96e52981]` beside its claim. The client then displays the original title and header lines 2–5, the Arizona row at line 13, the release at line 71, and the physical address U13. The client preserves the original answer text. Arithmetic, comparisons between cells and the meaning of a special printed symbol require their own evidence. A content hash identifies a result inside this local library. It does not authenticate another publisher or client. [Original change workbook](libraries/census/originals/census25-chg.xlsx) · [Readable source](libraries/census/corpus/census25-chg.xlsx.md)

## Try the local reader

From the repository root, run the following command with the project Python environment active. This prints the original rows and exact native cell alongside its token. The same command accepts `--mode ordinary` to inspect the underlying worksheet response.

```sh
python -m fli_demo.worksheet_cell_receipts \
  --corpus demo/source_context/libraries/census/corpus \
  --mode cell_receipts \
  --request '{"name":"read_worksheet_cells","arguments":{"row":"Arizona","workbooks":["census25-chg.xlsx.md"],"columns":["U"]}}'
```

Omit `--request` to run the local stdio MCP server. Its three tools are passage search, worksheet row search and exact cell reading. When one row search contains several dated releases, every token remains specific to the originating release. Older or unrelated workbooks can stay in the same library. Without an available original workbook the underlying tool can still return its projected sources and supplies no verified cell tokens. This wrapper supports the document adapter's single-sheet native tables with an authored header declaration, full-width title and explicit printed release.

To replay the exact displayed Arizona citation without a model call, use this local example.

```python
from pathlib import Path
from fli_demo.worksheet_cell_receipts import CellReceiptServer

server = CellReceiptServer(Path("demo/source_context/libraries/census/corpus"))
packet = server.call(
    "read_worksheet_cells", {"row": "Arizona", "workbooks": ["census25-chg.xlsx.md"], "columns": ["U"]}
)
raw = "Arizona ranked eighth for annual percentage growth [cell-b9b0171c96e52981]."
displayed, used, warning = server.resolve(raw, [packet])
assert len(used) == 1 and warning is None
print(displayed)
```

A native-reader example uses ChatGPT-authenticated Codex and consumes included quota. Use a new local output directory for each session.

```sh
python scripts/ask_cell_receipts.py \
  --corpus demo/source_context/libraries/census/corpus \
  --folder /tmp/census-arizona-example --mode cell_receipts \
  "In the 2025 change workbook, how did Arizona rank for annual percentage population growth?"
```

## Source verification

A separate direct-XML audit rebuilt all 3,135 data-cell bindings from the original four Census XLSX files. It checked 228 source rows, 7,125 enclosing column-header anchors and 48 literal special markers. All 3,135 hashes and source ranges matched. The exact lookup and row search produced the same token for the same cell. A separate test workbook verified withholding tokens when a leaf header or individual datum is missing. Other tests cover two columns with similar labels, stale originals, changed values and source text, off-page cells and absent geographies. Qualification record · [Independent XML verifier](evaluation/benchmark_cell_receipts.py)

The local representation adds the largest packet overhead on a broad row search. Here are the recorded median structured JSON sizes and token estimates from 514 matched calls. Every pair returned identical original evidence. Input tokens use a local proxy. Actual Codex session usage also includes prompts, tool descriptions and the conversation. Local cost measurements

| Requested result | Distinct queries | Ordinary bytes | With cell citations | Ordinary token estimate | With cell citations |
|---|---:|---:|---:|---:|---:|
| One selected cell | 228 | 2,152 | 2,463 | 836 | 971 |
| All values in one workbook row | 228 | 5,056 | 5,758 | 1,732 | 2,080 |
| Row search across workbooks | 58 | 11,917 | 14,743 | 4,283 | 5,682 |

Reproduce the offline checks with the following commands.

```sh
python demo/source_context/evaluation/benchmark_cell_receipts.py
python demo/source_context/evaluation/measure_cell_receipt_packets.py
pytest -q tests/test_worksheet_cell_receipts.py tests/test_worksheet_cells.py tests/test_worksheet_grid.py
```

## Native development comparison

The frozen protocol uses all twelve previously consumed Census questions. It schedules two repetitions of each method on the smaller model, the same four-call allowance and the same three tool descriptions. Every native response retains both its raw text and the cited sources displayed to the reader. The ordinary and receipt conditions can differ in the actions taken by the model after the identical opening search. [Paired development protocol](worksheet-cell-receipt-protocol.md) · [Runner](../section_discovery/evaluation/run_native_cell_receipts.py)

With the original top-level instruction to cite filename and line ranges, the ordinary reader produced 17 fully supported answers in 24 sessions. The optional cell index produced 19. All requested facts were correct in 19 and 21 sessions respectively. Across matched question repetitions, the cell-index condition scored four gains, two losses and eighteen ties. The reader selected **zero cell tokens**, despite receiving eligible tokens in 22 of its 24 sessions. All raw and displayed answers were identical. The difference in scores involved other reading, retrieval and citation choices. The result supplies no observed accuracy gain from expanding a cell citation. Original 48 native answers and 106 replayed packets · Attribution and 100 verified blind reviews

The ordinary and optional-index arms used 1,561,694 and 1,626,320 provider input tokens respectively. Median session time was 12.25 and 12.68 seconds. These totals include the full native client and its cached context. All 55 previous cell-arm study packets from both model tiers also reproduced byte-for-byte through this study's ordinary arm.

A second sealed comparison uses one revised top-level instruction that explicitly permits either original line ranges or supplied cell tokens. The MCP initialization still asks for original source line ranges and the tool descriptions explain token expansion. The two arms again get the same instructions. An additional blinded review compares any explicitly expanded treatment answer with the same model-written wording and its unexpanded citations. [Neutral-choice protocol](worksheet-cell-citation-choice-protocol.md)

The neutral instruction led the smaller reader to choose **26 cell citations in 13 of its 24 treatment answers**. The ordinary arm produced 18/24 fully supported answers and the optional cell arm produced 19/24, with three matched gains, two losses and nineteen ties. All requested facts were correct in 19/24 and 21/24 respectively. Independent graders checked the same 13 answers that used tokens before and after citation expansion. Eleven had all requested facts correct in either presentation. Those eleven gained complete support when their explicit tokens opened the original worksheet cells. None of the 13 had complete conventional source support with the tokens left unresolved. The remaining two both interpreted a printed dash as an unavailable percentage, though the release's legend says that the value rounded to zero. Native cell citations supported the displayed marks and did not supply their legend. 48 native answers and 99 replayed packets · Attribution and 129 verified independent judge calls

Twenty-three of the 26 selected tokens identified an exact physical address listed in the independently prepared answer key. The other three were original cells offered by the tool. Twelve answers gained complete annotated source coverage for at least one fact through citation expansion. On this run the ordinary and optional-index arms consumed 1,451,207 and 1,470,289 provider input tokens. Their median session times were 14.95 and 14.16 seconds. The two arms' scores, rates of tool use and timings describe these specific repeated questions.

For full offline packet reconstruction, substitute a temporary private work directory for `/tmp/cell-native-replay`. Replay stages read local files and spend no provider quota.

```sh
python demo/section_discovery/evaluation/run_native_cell_choice.py replay \
  --work /tmp/cell-native-replay --quota-state /tmp/cell-native-replay/quota \
  --output records/local-native-census-cell-citation-choice-20261203.json \
  --until 2026-12-03T22:42:00+00:00
python demo/source_context/evaluation/analyze_cell_receipt_trials.py \
  --record records/local-native-census-cell-citation-choice-20261203.json
```
