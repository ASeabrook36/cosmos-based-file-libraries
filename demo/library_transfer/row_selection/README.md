# Return the original records that answer a table question

An agent may need to return a city name, the records meeting a condition, or the name beside a maximum. This local MCP server searches a whole mixed library and offers a row-selection action when a search hit belongs to an original SQLite table. The same search also returns ordinary passages, nearby reads, whole-source reads when affordable, verified scalar calculations and verified edition lists. Each hit advertises only the operations its source can support.

## Run the example

```sh
.venv/bin/python -m demo.library_transfer.row_selection.replay
```

The script asks which district covers the largest area across 197 source records. The first hit supplies the district table and its actual column names. The existing maximum calculation reports 13,765.8. Selecting the name and area from the top row of a descending area sort returns **Pozo Almonte and 13,765.8 square kilometers**. Another server process reopens the receipt and all five original district records. The script also compares the answer with a separate read of the original database. Recorded local replay

For arbitrary searches, start the read-only stdio server against either assembled library. The SQL action is available in panel B. Both panels use the local study’s pinned MiniLM encoder and original source caches. The 48-question answering benchmark uses the earlier scalar-only reader.

```sh
.venv/bin/python -m demo.library_transfer.row_selection.service --panel B
```

`search_library` accepts a natural-language query. The returned hits include a source ID, revision, original character ranges and available actions. Use the zero-based positions in a table hit's ordered `columns` array for both scalar calculations and row selection. A `select_rows` plan projects one or more fields, optionally filters, eliminates duplicate values, sorts, and applies an explicit limit. A receipt binds the source, revision, plan and digest of supporting rows. Pass it to `open_selection` to inspect paginated original records. Oversized results return an explicit reason. The current operation is confined to a single physical table. Grouping and joins require a different plan. [Local service](service.py) · [SQLite execution and proof](adapter.py)

## What was verified

Of 1,177 previously unused human question and program pairs from two public benchmarks, **269** bounded row-selection requests returned a result. Every result agreed with the released SQL and reopened from the original database. Four were empty results. In Spider, all 254 successful cases had tables that fit as complete text at 1,900 tokens. In KaggleDBQA, 12 of 15 successful cases had original tables larger than 5,000 tokens. Most underlying Spider databases had appeared in earlier studies. This comparison used plans translated from the authors’ SQL. It measures execution and coverage. Agent plan choice and fully supported answers are separate outcomes. [Complete results, exclusions and independent source checks](../../../records/library-transfer-20261206/row-selection/readout.md)
