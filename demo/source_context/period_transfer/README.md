# Calendar dates in a box-office workbook

This synthetic ticket ledger is a source-retrieval challenge. The original workbook and twelve questions were written separately from the experimental date-matching reader. Each question has an original cell that must appear when the date is available, and a set of cells with the requested time interval. Three questions ask about dates absent from the sheet. The full source row always contains every column. This test scores which cells the reader highlights beside their source dates.

For Coral Arcade, March 1, March 4 and March 31 of 2024 have different ticket counts. Two more pairs of columns are annual changes ending on different March dates. A third pair uses the same ending date but a different starting year. April, the calendar-year total and the October 2025 publication date supply additional competing interpretations. The percentage beside a requested ticket change is allowed when both refer to the exact same interval.

The preregistered SHA-256 values below cover the entire original file and question manifest, including expected and permitted physical cells.

| File | SHA-256 |
|---|---|
| attendance.xlsx | 67a2ba0ed32788957d227d7c62420abd94e2f12bedd561770e5971d78feb2f5a |
| questions.json | f4aa674038dba28e8a92c0058b62f02e9184fc42aa3bf14ffc77013e587dce4e |


## What the local readers selected

Across 12 original questions, the calendar-aware reader highlighted every required cell on all nine answerable questions and withheld highlights on all three absent dates. Its 14 suggested cells all belonged to the requested periods. Matching by year alone produced 86 highlights, 76 outside the requested periods. The calendar-aware reader returned 34,822 evidence bytes across the twelve questions, versus 45,167 with year matching and 32,472 with only the original rows and header paths. Every original row, title, date and source citation was identical between these three views. The evaluator verified all suggested values and the original merged header paths in the native XLSX.

Run the following command from the repository root to repeat all 36 real MCP searches. The supplied reader hash identifies the implementation fixed before the independent questions were released.

```sh
.venv/bin/python demo/source_context/evaluation/verify_period_transfer.py \
  --reader-sha c559f8333ebbe4d07157ca36f8987308c281a63ae2701d647debcaf02c8b37a8 \
  --output /tmp/box-office-date-selection.json
```

A case passes this source-selection check when all required data cells appear in the hints and every hinted cell has an allowed date or interval. A missing date passes if the reader supplies zero hints. This measures the retrieval packet. All cells selected per question

## Which original lines did the answers cite?

A separate audit checked all 36 first answers under the same citation rule. For a reported number, its explicit citations must cover the original heading on line 3, the date or measure on line 4, and the Coral Arcade row on line 7. For the three unavailable dates, lines 3–4 establish which dates the table offers. The audit counted same-file shorthand such as `attendance.xlsx.md:L3-L4, L7`. It verified every cited line against the source hash and the exact packet delivered to that answer. Only ranges explicitly named in the answer earned credit.

| Source presentation | Original blinded fully supported | Factually correct | Factually correct with all required lines cited |
|---|---:|---:|---:|
| Passages | 11/12 | 11/12 | 11/12 |
| Year-based hints | 11/12 | 11/12 | 9/12 |
| Exact-date hints | 11/12 | 12/12 | 9/12 |

On P04 all three answers correctly reported **307 tickets**. The two answers with hints both cited only line 7, which contains 15 cells. One received a passing blinded grade and the other failed. Neither passes the explicit-line audit, because the March 4 date is on line 4 beneath the ticket-sales heading on line 3. The passage answer cited lines 1–11, covering both headings and the row. This sensitivity check retains every original verdict. Original grades · All 36 citation checks
