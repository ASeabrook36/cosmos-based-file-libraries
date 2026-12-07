# Multi-part retrieval development result

**The candidate missed the predeclared replication gate.** Searching separately for explicit parts of a question recovered two additional complete answers’ worth of evidence over ordinary passages across 78 development questions. The improvement over passages appeared in one of three libraries. The ordinary structure reader found two more complete evidence sets than the candidate and was faster. The experiment measured source exposure. It did not run answer models.

| Reader | Complete at 450 tokens | Complete at 900 tokens | Individual claims at 900 | Mean evidence tokens at 900 | Median retrieval ms at 900 |
|---|---:|---:|---:|---:|---:|
| Ordinary passages | 48 | 60 | 105 | 888.1 | 11.8 |
| Passages with neighbors | 45 | 58 | 102 | 887.4 | 11.7 |
| Ordinary structure | 52 | 64 | 109 | 887.7 | 15.4 |
| Multi-part passages | 47 | 59 | 101 | 888.8 | 22.9 |
| Multi-part with neighbors | 45 | 59 | 100 | 887.5 | 23.2 |
| Multi-part structure | 50 | 62 | 104 | 888.6 | 29.6 |

There were 78 questions and 125 keyed claims. Complete means that the single returned packet contained every keyed original witness required by the question. Only a published or manually specified alternative witness counts under this mechanical rule. At 900 tokens multi-part structure won four and lost two questions against ordinary passages. It won two and lost four against ordinary structure. At 450 it won six and lost four against passages, and won five and lost seven against ordinary structure. Each budget has 468 packets covering all six conditions. Each condition returns one packet per question.

| 900-token library | Questions | Flat | Nearby | Structure | Multi-part flat | Multi-part nearby | Multi-part structure |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fresh mixed library, now development | 36 | 24 | 24 | 27 | 23 | 25 | 23 |
| Historical governing passages | 24 | 20 | 18 | 22 | 20 | 18 | 23 |
| Historical governing passages, second set | 18 | 16 | 16 | 15 | 16 | 16 | 16 |

55 questions triggered expansion. The multi-part readers averaged 2.46 locally computed query embeddings per question, in one batched encoder request. Across all questions that is 59.1 search-query text tokens versus 34.4 for the ordinary readers. These are encoder inputs, not answering-model tokens or a billing estimate. All methods used almost the full evidence allowance. The 900-token p95 was 144.8 ms for multi-part structure, 42.9 ms for ordinary passages, and 90.5 ms for ordinary structure. This was a shared machine during other work. The median and tail include local encoding, ranking and packet construction; they exclude client/network and model generation.

On mixed-library E06, the candidate found both the January upward and February downward inflation drivers, where ordinary passages omitted one. Other splits lost essential context. On I03, “which was wider?” and “Give both path lengths and maximum widths?” brought inflation releases into an Iowa tornado comparison. On E05, “when had it last slowed?” brought two Austen novels into an inflation lookup. Supplying the original full-query rank as a prior did not reliably protect the other clauses from these mismatches. Longer original paragraphs can also lose mechanical full-line credit even if part of a sentence remains visible.

The same frozen mixed-library packets were later rescored with the independently reviewed character-level key. At 900 tokens, ordinary structure exposed all required evidence on 30/34 strictly scorable questions; passages and nearby text each reached 24/34, and multi-part structure reached 26/34. The ordinary structure gains were three incident questions, two fiction questions and one economics question, with zero losses. Counting the two questions requiring sibling-fact evidence gives 31/36, 24/36, 24/36 and 26/36 respectively. The stricter assessment of what text is actually necessary favors the original structure reader; splitting still fails to improve on it. Character-level rescore of all frozen packets

## Running the reader

Use `aspect_packet(engine, question, arm="structure", budget=900)` with the existing local Engine. The same function accepts `flat` or `nearby` for matched query-expansion controls. Each packet includes the actual aspect queries, original source IDs, digests and line/character offsets. Cached document embeddings can be reused. Query embeddings remain uncached.

```sh
.venv/bin/python -m pytest -q demo/library_transfer/aspects/test_reader.py
.venv/bin/python -m demo.library_transfer.aspects.evaluate \
  --fixture demo/library_transfer/fixture \
  --output /tmp/library-aspect-primary \
  --cache /tmp/library-aspect-vectors.sqlite
```

The development rule and implementation were frozen before scoring. The fixture author also implemented this strategy. The two historical sets share a task design, and the three corpora are not independent draws from customer traffic. No public B or C replicate was opened. [Frozen protocol](protocol.md) · Combined metrics · Paired wins and losses by ID · [Individual mixed-library results](../../../records/library-transfer-20261206/aspects/primary/summary.json)
