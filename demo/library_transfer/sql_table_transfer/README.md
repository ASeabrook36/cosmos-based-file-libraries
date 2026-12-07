# Replaying the original-database trials

The local trials compare source-backed scalar calculations with returning raw text from a known source table. The ordinary reader receives exact row counts, hybrid search hits and nearby original text. The source-only oracle projection also knows which columns the publisher's program needs. The separately recorded model trial gets the original question and schema and must choose its own operation.

[Spider source results](../../../records/library-transfer-20261206/sql-table-transfer.md) · [Spider model trial](../../../records/library-transfer-20261206/sql-large-table-native.md) · [Independent BIRD source results](../../../records/library-transfer-20261206/bird-large-table-transfer.md) · [Runnable workbook, Word and Markdown calculation MCP](../table_mcp/README.md)

## Offline replay

These commands assume the existing local repository virtual environment. The download command verifies approximately 552 MB of public benchmark archives and skips files already cached at their expected revision. All remaining commands run locally. The original full hybrid build requires the project's cached MiniLM encoder described in the [reader README](../reader/README.md). Replaying stored packets and source execution does not require new embeddings. The recorded model trial can be verified without new model calls.

```sh
.venv/bin/python -m demo.library_transfer.sql_table_transfer.fetch all
.venv/bin/python -m demo.library_transfer.sql_table_transfer.prepare
.venv/bin/python -m demo.library_transfer.sql_table_transfer.replay
.venv/bin/python -m demo.library_transfer.sql_table_transfer.report
.venv/bin/python -m demo.library_transfer.sql_table_transfer.native_grade
.venv/bin/python -m demo.library_transfer.bird_table_transfer.run
.venv/bin/python -m demo.library_transfer.bird_table_transfer.run --run
.venv/bin/python -m demo.library_transfer.bird_table_transfer.nonnull
.venv/bin/python -m demo.library_transfer.bird_table_transfer.nonnull --run
.venv/bin/python -m demo.library_transfer.bird_large_columns.stress
.venv/bin/python -m demo.library_transfer.bird_large_columns.report
.venv/bin/python -m unittest demo.library_transfer.sql_table_transfer.test_transfer
```

The reporting step reopens database revisions, exact source ranges, model receipts or executable reference programs as applicable. Initial production of the largest-table evidence records used `demo.library_transfer.bird_large_columns.finalize` after the source selection step. The archived recovery rule records an incomparability as a primary failure and evaluates SQL missing-value handling separately.

All rankings, selections and costs are local to these historical tests. The benchmark SQL is an independent evaluator and defines the oracle operation. Executing a model-chosen plan in a product requires the source's own read permissions, revision binding and value semantics. The native comparison charges the planning and final-answer calls to the operation arm.

The direct scalar renderer accepts an already selected expression and source table. This original music-store database has 3,503 tracks. The response includes the numerical answer, interpreted operation and source revision. The independent native trial measures how often a model can supply that expression itself.

```sh
.venv/bin/python -m demo.library_transfer.sql_table_transfer.direct_answer \
  /private/tmp/library-public-bench/spider-sql-transfer/spider_data/database/chinook_1/chinook_1.sqlite \
  Track '{"op":"avg","column":8,"filters":[]}'
```
