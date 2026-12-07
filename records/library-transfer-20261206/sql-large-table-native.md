# Model-chosen calculations on the larger original Spider tables

The study uses 24 original, separately authored questions on 17 physical tables across 12 databases, with more than 5,000 source tokens in every table. Each reader was given the source table name. Two proper native model tiers each answered all 24 questions under three conditions.

| Model | Source / allowance | Correct value | Fully supported | Mean source tokens | Mean provider input / output | Median seconds |
|---|---|---:|---:|---:|---:|---:|
| Luna | Passages 900 | 3/24 | 1/24 | 900 | 12367 / 125 | 6.7 |
| Luna | Passages 5,000 | 3/24 | 2/24 | 4999 | 16431 / 119 | 7.2 |
| Luna | Calculation with model planning | 13/24 | 13/24 | 241 | 24551 / 152 | 14.7 |
| Sol | Passages 900 | 5/24 | 3/24 | 900 | 14425 / 104 | 7.2 |
| Sol | Passages 5,000 | 6/24 | 3/24 | 4999 | 18489 / 125 | 7.2 |
| Sol | Calculation with model planning | 20/24 | 19/24 | 206 | 27670 / 158 | 13.0 |

The Luna planner issued a complete-source operation 23/24 times and its expression agreed with the publisher’s operation 21/24 times. Sol reached 24/24 and 22/24. Matching an answer by coincidence earns only value agreement. The complete-support column requires the original executable answer, a citation present in the actual evidence and complete evidence for an equivalent calculation. Every provider event and original-source calculation was replayed.

The ordinary agent received a complete source row count alongside hybrid passages and the best adjacent passage. The calculation agent saw the same known table, then chose its own expression from a schema and up to three examples. A complete result was passed to a second genuinely separate model call with a compact interpreted expression and source receipt. Declines fell back to the ordinary 900-token packet. The source and provider totals charge both model calls and retained repeat attempts. Source certification is stricter than merely getting the number. The paired ordinary cases may find the right value on incomplete rows.

The preregistered grade recognizes permutation of equivalent conjuncts and normalization of literals. Other syntactically different expressions are conservatively classified as unverified. The supplied numerical result comes from original SQL, so it can disagree with the semantics intended by an English question, including padded codes in the airport data. The study covers known-table aggregate tasks; it cannot measure table discovery, broad query prevalence or prose retrieval. Only one selected question is from Spider’s separate published test split.

[Per-case decisions and costs](sql-large-table-native/results.json) · [Original source test](sql-table-transfer.md) · [Protocol](../../demo/library_transfer/sql_table_transfer/native_protocol.md) · Account and attempt ledger
