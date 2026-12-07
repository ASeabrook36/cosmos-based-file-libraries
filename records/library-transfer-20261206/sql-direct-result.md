# Returning the verified calculation directly

On 24 larger source-table questions answered by two native model tiers, the direct response path delivered 39/48 fully supported values. The ordinary 5,000-token reader delivered 5/48, and the two-turn calculation reader delivered 32/48. The same questions and real provider turns underlie all four conditions.

| Model | Path | Native calls per question | Correct value | Fully supported | Confident wrong value | Model evidence tokens | Mean provider input | Median seconds |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Luna | Passages 900 | 1 | 3/24 | 1/24 | 2/24 | 900 | 12367 | 6.7 |
| Luna | Passages 5,000 | 1 | 3/24 | 2/24 | 1/24 | 4999 | 16431 | 7.2 |
| Luna | Plan, calculate, answer | 2 | 13/24 | 13/24 | 8/24 | 241 | 24551 | 14.7 |
| Luna | Return verified scalar directly | 1.04 | 20/24 | 19/24 | 3/24 | 199 | 13489 | 6.4 |
| Sol | Passages 900 | 1 | 5/24 | 3/24 | 0/24 | 900 | 14425 | 7.2 |
| Sol | Passages 5,000 | 1 | 6/24 | 3/24 | 0/24 | 4999 | 18489 | 7.2 |
| Sol | Plan, calculate, answer | 2 | 20/24 | 19/24 | 3/24 | 206 | 27670 | 13.0 |
| Sol | Return verified scalar directly | 1.00 | 21/24 | 20/24 | 3/24 | 162 | 14067 | 6.9 |

A model sees the known table, schema and sample, then chooses a source operation. For a complete scalar count, distinct count, sum, average, minimum or maximum, the client can show the service’s interpreted expression, precise result and verified source receipt immediately. Other choices go to the original 900-token reader and incur both the planning and fallback answer calls. A caller must actually want a scalar response. The ordinary readers were given the source row count and authentic hit/neighbor text. No benchmark query is consulted by either path.

The direct path used 3,681.8 provider input tokens less and 0.1 seconds more per question on average than a single ordinary 5,000-token response in this recorded sample. Its compact user-facing terminal response averaged 177 serialized tokens. These are separate from the evidence seen by the model. Provider totals charge all actual accepted attempts and retained exclusions. The plan and fallback receipts are real. The direct endpoint was executed offline from the issued plan over the original database, so the latency figure combines measured components, not a second live user-interface trial.

The two tiers issued 47/48 immediately usable complete scalar expressions. The direct path produced 6/48 confident wrong values and 8/48 confident values without verified agreement to the public operation. A source receipt proves that the displayed expression was applied completely. It does not establish whether the model chose the right expression. The public question cohort was selected for known-table scalar aggregates, and only one large case came from the separate published test split.

[Per-question direct routing and costs](sql-direct-result/results.json) · [Observed two-turn and ordinary answers](sql-large-table-native/results.json) · [Runnable local renderer](../../demo/library_transfer/sql_table_transfer/README.md) · [Prospective decision rule](../../demo/library_transfer/sql_table_transfer/direct_protocol.md)
