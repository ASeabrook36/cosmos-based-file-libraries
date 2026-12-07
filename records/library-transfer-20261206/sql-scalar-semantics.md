# Preserve database semantics and show what was counted

When the original table already lives in SQLite, use SQLite to compare values and execute the calculation. On 80 fresh publisher-supplied single-table programs in 80 Spider databases, the source-native adapter reproduced **80/80** standard SQL results. The earlier text-table adapter reproduced 79/80. On six qualifying KaggleDBQA questions from two additional databases it reproduced **6/6** and the text adapter 3/6. These experiments supplied the correct program and target table. The gain measures execution fidelity. It does not establish that a model will choose that program from a person’s question. Selection and full-source replay · Independent KaggleDBQA results

The adapter keeps database equality, stored text, numeric comparison, column collation and SQL’s three-valued logic. It distinguishes counting physical rows, counting non-null column values and counting distinct non-null column values. Every result carries the original database revision, expression, number of rows examined, number matched, number with unknown predicates and a hash of the original row IDs, predicate decisions and operands. The receipt reopens a bounded slice of those original rows for inspection. The operation reads one known native table and supports conjunctions of validated predicates and scalar aggregates. Free-form SQL is unnecessary on the tool interface. [Adapter and receipt validation](../../demo/library_transfer/sql_scalar_semantics/adapter.py) · Real stdio demo

## Independent source tests

| Source and test | Questions or probes | Verified with native SQLite | Earlier generic reader |
|---|---:|---:|---:|
| Spider, source-balanced draw from all qualifying programs | 80 | 80 | 79 |
| Spider, union of the above and the targeted count challenge | 208 | 208 | 205 |
| KaggleDBQA, all qualifying human test questions in four screened domains | 6 | 6 | 3 |
| Analyst-generated probes from actual Spider cells | 59 | 59 | 1 |

The Spider draw excluded all 75 databases scored in the previous experiment. Of 10,181 original questions, 4,680 belonged to those databases and 534 qualified under the single-table aggregate and safety rules. The two overlapping draws covered 109 newly scored databases and 157 tables. The primary 80 included 63 training, ten development and seven official test questions. Their operations were 50 row counts, 15 distinct counts, 11 averages, three maxima and one non-null count. Across the union, the two additional generic retrieval failures were distinct-value disagreements. Tables ranged from two to 11,060 rows, with a median of ten. These are research benchmark databases, and the SQL program and filter are supplied by the publisher. [Frozen protocol](../../demo/library_transfer/sql_scalar_semantics/protocol.md) · Original selection · [Spider benchmark](https://yale-lily.github.io/spider)

The six independent KaggleDBQA test questions came from baseball and soccer. Of the 86 official questions screened in four preregistered domains, no additional question matched the supported grammar. Their real tables held 18,846–179,571 rows. Two generic failures were unsupported counts of non-null values and one was a numeric predicate over a column containing NULL. This draw fell below the predeclared minimum of 12 questions across three databases for testing the model planner. No new model calls were run. [External screening protocol](../../demo/library_transfer/sql_scalar_holdout/protocol.md) · Pinned source hashes · [Original KaggleDBQA project](https://github.com/Chia-Hsuan-Lee/KaggleDBQA)

The engineered probes deliberately exercised failure conditions. The 59 probes included 30 case-sensitive comparisons, ten distinct-value queries, seven inequalities with missing values, seven non-null counts and five exact comparisons involving whitespace. They show that the repair handles those conditions when they occur. They do not estimate how frequently users encounter them. Probe selection · Outcomes and original receipts

## What did the question mean by “how many”?

The 154-question count challenge deliberately included 74 distinct-count requests, 79 row counts and one count of non-null values. Each method received the correct table and identical publisher-supplied filters. The experimental disambiguator saw the original question and actual column names and foreign keys. It did not see the aggregation or counted column from the answer key.

| Outcome | Always count rows | Identify the counted entity first |
|---|---:|---:|
| Correct single answer | 90 | 104 |
| Wrong single answer | 64 | 2 |
| Two labeled counts | 0 | 10 |
| Unresolved | 0 | 38 |

On 58 cases the bound entity count equaled the row count. Eight clearly named physical-row requests were answered correctly. Of 40 explicitly distinct requests where the reader chose a field, 38 agreed with the published SQL. Nine of the ten double answers included the publisher's value. Distinguishing rows from entities gains 14 correct single answers while avoiding 62 wrong single answers on this enriched test. It also leaves 48 questions without a single answer. On the 18 official-test cases the disambiguator returned 13 correct single answers compared with ten for the row counter. No model chose the qualified column in this study. Per-question decisions · [Noun-to-column rule](../../demo/library_transfer/sql_scalar_semantics/grain.py)

For the earlier tennis question, a read-only MCP server found three qualifying match rows but only two distinct winners. It returned both counts with names. A second server process reopened all 278 original rows and confirmed the repeated winner ID. Two fresh mistakes show the limit of the rule. On a request to count distinct neighborhoods, it bound the store ID and returned nine instead of six. On a question about students who play video games, it offered ten registrations and six distinct games. The published answer counted five distinct students. In a separate request for “distinct courses,” the reader’s ten distinct courses disagreed with a published SQL program counting 20 non-null course entries. The reported score keeps that discrepancy. Tennis receipt · All decisions and source programs

## Cost and the earlier mistakes

Across the 208 Spider cases, warm execution of the published SQL took **0.005 ms median**, **0.021 ms p95**. Computing the full source receipt took **0.126 ms median**, **0.522 ms p95**. The SQL timing follows a confirming execution of the same query. The receipt must also scan and hash each inspected row, including nonmatches. These figures exclude opening, hashing and indexing an entire source file, MCP transport and model planning. The experiment opened about 324 MB of original database files across its 109 databases and needed no new embeddings. For large sources the full proof can dominate: the separate large-table BIRD control took 37.71 ms median even for bare SQL. Matched measurements · [Large BIRD database controls](bird-large-table-transfer.md)

A retrospective replay applied the new adapter to the original six wrong model-issued numbers. Three became correct, two remained wrong and one unsupported substring predicate declined. Both ATO airport results became zero. For APG, one model's original plan contained the leading space itself, so faithful execution still counted 11. The other model's plan correctly returned zero. In tennis, one planner still requested a physical row count. Executing a wrong plan faithfully cannot recover the intended entity. Applying the repaired adapter to the 20 previously studied BIRD reference programs matched all 20. These revisits are separate from the fresh Spider and KaggleDBQA tests. Original plans replayed verbatim

**Pilot implication.** Use adapter-native comparison and expose the field or physical row that the operation counted. A named pair of interpretations is appropriate when two defensible readings differ. Treat a wrong entity binding as a remaining source of numeric error even with a verified calculation receipt. There is no new end-to-end supported-answer score for this repair. [Run the offline checks and MCP demo](../../demo/library_transfer/sql_scalar_semantics/README.md)
