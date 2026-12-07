# Read-only original SQLite scalar operations

Use the project's existing local Python environment. The benchmark cache lives under the system temporary directory. These optional fetch commands restore the checksum-pinned public source files used by the study.

```sh
.venv/bin/python -m demo.library_transfer.sql_table_transfer.fetch spider
.venv/bin/python -m demo.library_transfer.sql_scalar_holdout.fetch
.venv/bin/python -m demo.library_transfer.sql_scalar_holdout.fetch --databases --source TheHistoryofBaseball --source WorldSoccerDataBase
```

The following commands test the operation, reopen all 278 original tennis records through two fresh MCP processes, and re-execute the sealed transfer against ordinary SQL. The report verifier materializes missing original SQLite database members from the checksum-pinned Spider release.

```sh
.venv/bin/python -m unittest demo.library_transfer.sql_scalar_semantics.test_semantics
.venv/bin/python -m demo.library_transfer.sql_scalar_semantics.report
.venv/bin/python -m demo.library_transfer.sql_scalar_semantics.stdio_replay
```

The bound source table can be served directly. See the command's `--help` for database and table arguments. The tools validate operations, original revision, operand fields and range bounds. Caller-visible alternatives depend on resolving an unambiguous source column. The original filters still need to be chosen correctly. [Transfer results](../../../records/library-transfer-20261206/sql-scalar-semantics.md)
