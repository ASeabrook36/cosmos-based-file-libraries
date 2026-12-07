# Matching worksheet columns to the requested date

The 2023 Census change table has two Mississippi columns labeled **Number**. The column under July 1, 2022 to July 1, 2023 shows a gain of 762 people in L35. The column under April 1, 2020 to July 1, 2023 shows a loss of 21,616 in N35. Asked for the year ending July 1, 2023 and the period since the April 2020 base, the earlier year-based reader highlighted only the second of those two numbers. The experimental reader highlighted both, with the source row and both printed date ranges available to check.

When asked for New Hampshire on October 1, 2022, the earlier reader highlighted three July cells. The experimental reader returned the original evidence with zero date hints. Neither workbook gives an October observation.

## What the replay established

| Frozen retrieval behavior | Earlier year-based hints | Experimental date hints |
|---|---:|---:|
| Highlighted cells across 12 previously used questions | 87 | 37 |
| Gold data cells highlighted out of 18 | 16 | 17 |
| Mississippi change figures highlighted out of two | 1 | 2 |
| July cells highlighted for the unavailable October date | 3 | 0 |

The total of 18 covers numeric data cells. A nineteenth reference, Minnesota’s workbook release date, appeared on its ordinary source line. All 12 experimental search responses contained exactly the same original source bytes and citations as the shared-header reader. A local stdio MCP client replayed each question, and an independent workbook check verified all 37 selected values, 85 ordered header anchors and their merge geometry. The check also compared workbook hashes, physical titles and release dates. This replay measures retrieval behavior. No model generated or graded answers in this experiment. Machine receipt

The reader recognizes explicit calendar dates, closed intervals and a year ending on a named date. It can join a month and day in a merged parent heading to a year in the child heading. A named edition filters eligible workbooks. Under matching dates, all printed measures remain visible, including counts, percentages and ranks. Hints apply only to labeled rows already present in the response. A response gets at most 32 hints and 6,400 bytes of additional field content.

Two limitations remain visible. “Last year” in the Kentucky question gave the reader no explicit endpoint. Its cumulative percentage appeared among the hints and its annual percentage did not. The Alaska question supplied a date and asked about people under 18. All three highlighted cells belonged to that date, but the sources covered the whole population and a rank. A reader still has to inspect the population and measure labels before answering.

## Local replay

Run from the repository root in the project Python environment. The first command starts a read-only stdio MCP with one search tool. Add `--explain "question"` to print a single packet directly.

```sh
.venv/bin/python -m fli_demo.precise_worksheet_dates_mcp \
  --corpus demo/source_context/public_census/earlier_editions/corpus
```

To check the workbook evidence, reproduce the machine receipt in a temporary file and run the 21 focused cases, including invented gallery headers and dates, use these commands.

```sh
.venv/bin/python demo/source_context/evaluation/verify_precise_worksheet_dates.py \
  --output /tmp/fli-precise-worksheet-date-replay.json
cmp /tmp/fli-precise-worksheet-date-replay.json records/local-precise-worksheet-dates-20261203.json
.venv/bin/pytest -q tests/test_precise_worksheet_dates.py
```

Reader SHA-256 at release was `c559f8333ebbe4d07157ca36f8987308c281a63ae2701d647debcaf02c8b37a8`. The implementation uses English Gregorian calendar expressions and complete native heading paths. [Reader](../../src/fli_demo/precise_worksheet_dates_mcp.py) · [Local verifier](evaluation/verify_precise_worksheet_dates.py) · [Source workbooks and independent observations](public_census/earlier_editions/)
