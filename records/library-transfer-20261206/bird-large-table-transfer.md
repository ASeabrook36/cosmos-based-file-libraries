# Larger database records put the raw evidence limit in view

An independent BIRD trial covered 20 human questions on nine original tables in five domains. The physical tables contained 17,686–174,285 rows. Given the correctly specified counting operation, a source scan supplied the published SQLite value and covered every required row on 18 of 20 questions. A reader that received the exact predicate columns and even saw matching rows first certified none at 900 or 5,000 tokens. It nevertheless reached the correct number on 12 and 15 questions respectively. This makes the distinction between answering correctly and proving that all matching rows were counted visible.

These are disjoint questions selected from an independent benchmark, using its authors’ corrected questions, executable SQL and original SQLite sources. A registered source-only screening step chose all programs before execution. All methods knew the correct table and operation. The evaluator gave this raw-text control matching original rows first and withheld the number of additional matches. There are no model answers in this study. [Original corrected BIRD release](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) · [Pinned original database archive](https://huggingface.co/datasets/HAL-9001/bird-dev/tree/837584317bf7e3d86a3f6d257bd5553b7e03e171)

## Transfer at the original source limits

| Eligible questions | Size | Raw hybrid 900 | Exact columns 900 | Raw hybrid 5,000 | Exact columns 5,000 | Complete action |
|---|---|---:|---:|---:|---:|---:|
| Original aggregate grammar | 901–5,000 | 0/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| Original aggregate grammar | Above 5,000 | 0/1 | 0/1 | 0/1 | 0/1 | 1/1 |
| Certified non-null COUNT(column) | 901–5,000 | 0/6 | 5/6 | 6/6 | 6/6 | 6/6 |
| Certified non-null COUNT(column) | Above 5,000 | 0/3 | 0/3 | 0/3 | 2/3 | 3/3 |

The original physical limits allowed 25,000 rows, 32 columns and up to 160,000 primary source tokens. Only 6 of 1,534 published questions met the full original grammar and source limits within the registered domains. The first supplement accepted another 9 by verifying that a counted column had zero NULLs in its current source revision, making COUNT(column) equivalent to a physical row count. Other programs involved unsupported joins, expressions, conditions, domains or larger sources. Of 25 further physically oversized cases eligible for the streaming stress test, 20 distinct questions survived deduplication and source balancing. Across these three screens, 40 of the 1,534 original questions qualified and 35 were selected. More general joins and grouping were outside the capability tested.
## When the source has more than 17,000 rows
| Method on the 20 stress questions | Correct values | Completely supported |
|---|---:|---:|
| Matching original rows first, 900 | 12/20 | 0/20 |
| Matching original rows first, 5,000 | 15/20 | 0/20 |
| Ingestion-time per-column frequency counts | 5/20 | 5/20 |
| Streaming the required columns of every original row | 18/20 | 18/20 |

California school records, a card catalog, a Q&A community, Formula 1 standings and student-club ZIP codes contributed cases. The original school table had 49 columns and the card table had 74. A cap on document text width had previously excluded both. Reading only the original predicate columns made exhaustive inspection practical. Every result stores the original database revision, physical row ID digest and hash of the predicate values examined.
The two strict streaming failures involved missing numeric inputs. Original vote and post records contain SQL NULLs for a numerical comparison. The generic table reader correctly declined incomparable source data. Under a separate sensitivity treating missing predicate values as nonmatches, both results matched SQLite (87 and 7), bringing the count to 20/20. A verification query confirmed that the problematic fields contained actual SQL NULLs and no stored blank strings. This behavior belongs to the source's comparison semantics.
## What preprocessing bought
At ingestion the local service measured exact value frequencies for every source column with at most 256 distinct values. It spent 9.5 seconds on nine original tables and retained 36,631 serialized bytes for 79/188 columns. The index could supply 5/20 full answers immediately. Ten other questions needed multiple predicate columns. The frequency of each value in isolation leaves their overlap unknown. Three involved a column above the cardinality limit and two hit the missing-value rule.
Across all 20 cases, warm SQLite executing the original published query took a median 37.71 ms (seven repetitions per case). On the five cases with a usable precomputed frequency inventory, its in-memory lookup took a median 0.701 ms and direct SQLite took 41.53 ms. Both bypass returning entire tables as model text. The existing database already performs exact queries efficiently. Feature activation and source scope remain the relevant product questions.
Primary receipts · Non-null supplement · Large-source records · Streaming replay verification · [Original SQLite timings](bird-large-counts/native-sql-timing.json) · [Source-only scale protocol](../../demo/library_transfer/bird_large_columns/protocol.md)
