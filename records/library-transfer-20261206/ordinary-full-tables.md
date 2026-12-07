# What happens when the ordinary agent can read the entire original table

On 32 original human questions, Sol returned the published values for 28/32 and a fully supported answer for 27/32. Luna reached 17/32 and 17/32, respectively. Each answer used one actual source-only model turn with the same instructions, schema and support rubric as the smaller-budget native calculation study.

| Models | Correct published values | Fully supported | Mean visible source tokens | Mean provider input (cached subset) | Mean provider output | Median seconds |
|---|---:|---:|---:|---:|---:|---:|
| Luna | 17/32 | 17/32 | 714.5 | 12182 (5212) | 90 | 6.04 |
| Sol | 28/32 | 27/32 | 714.5 | 14240 (3880) | 94 | 6.57 |
| All | 45/64 | 44/64 | 714.5 | 13211 (4546) | 92 | 6.45 |

**How large were the tables?** They contained 17 data rows at the median and 60 at the maximum. The full original table, one original line-range citation and the same small preview took 204–2,575 rendered tokens, with a median of 515. Twenty-five of the 32 fit even in 900 tokens. The original 900-token ranked-neighbor control exposed every nonempty data cell on 23/32. Giving tables in their physical source order when they fit is also a presentation change.

Across the entire public unseen split, 4,271/4,344 questions referenced a full table that fit under 5,000 tokens. 3,393 also fit under 900. A many-thousand-row worksheet is a different task from most of this benchmark.

Two independent blinded reviews examined all 45 candidate answers that matched the published values. A third reviewer decided disagreements. The rubric requires a genuine source citation and enough evidence for every requested row relationship or calculation. Each grade was replayed against its original session and source coordinates.

Provider input includes the measured cached subset. Accepted attempts and any excluded source-only turns are included. Offline grading is excluded from per-answer latency and tokens. The audited ledger recorded 89 accepted attempts and 0 excluded attempts. All recorded account meter readings were under the 90% safety cutoff. No Azure was used.

[Per-question answer and cost records](native-table-ordinary-5k/results.json) · Complete support votes · Source-size census · [Frozen procedure](../../demo/library_transfer/table_5k/protocol.md)
