# Verified calculations on an original table hit

Pass the selected hit’s original table record to `calculate.menu(source)` and `calculate.execute(source, plan)`. The menu lists supported operations, comparisons, zero-based column IDs (their positions in the column-name array) and the complete row count. The success response pairs a short `[C]` citation with a separate full receipt. The citation names the source, operator, fields, filters, returned values, inspected row count and matches. A compact response never truncates a certified value. A failure returns an uncited reason and an empty result. The cap is 700 tokens.

| Original source | Supported calculations | Comparison and missing-value semantics |
|---|---|---|
| Released WikiTableQuestions TSV | Row or distinct counts, unique-value lookup, min/max/sum/average, argmin/argmax, nth/last row, difference between two individually identified rows | The existing display-table reader normalizes case and whitespace. Arithmetic rejects incompatible units or nonnumeric operands. Original cell strings and coordinates are retained in the receipt. |
| Released SQLite database | Count all rows, count non-null values, count distinct non-null values, min/max/sum/average | Bind string filter values without trimming. SQLite applies the actual column affinity and collation. Use an explicit `isNull` or `notNull` predicate with an omitted or empty value to test missingness. A returned null is labeled SQL NULL. |

SQLite grouping, joins, arbitrary sorts and list projections are outside this scalar tool. The original text reader remains available for those requests. Dates left as text retain their declared source semantics. Text-table arithmetic uses the existing numeric parser. The underlying source and schema have to agree with the complete indexed projection before a result can receive a citation.

For an independent source check, the following command issues and reopens a real filtered calculation on every one of the 24 original tables. It reads no benchmark questions or grading keys.

```sh
.venv/bin/python -m demo.library_transfer.mixed_operations.verify_tables
.venv/bin/python -m unittest demo.library_transfer.mixed_operations.test_calculate
```

The recorded operation displays occupied 57–107 tokens on Wikipedia tables and 64–74 on SQLite tables. These are source-only checks of the interface. They do not establish which operation a model will choose. Verified original-source receipts
