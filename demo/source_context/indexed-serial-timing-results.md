# Serial timing of the 54-file library

**Automatic row selection sped up the explicit ZIP lookup, with the correct answer in every run.** Across all four questions it was faster in 11 of 16 matched pairs. Fully supported answers were 13/16 with ordinary library search and 10/16 with automatic rows. Every GSA ZIP and absence answer was correct in both conditions. The smaller model sometimes selected the adjacent year in a Census table. Two of the three supported-answer differences came from a prose question where both servers returned identical packets for every request the agents actually made. [Session results](../../records/local-context-indexed-serial-timing-20261203.json) · Packet equality replay

## Native sessions

The four cases were selected by frozen ID and independently assigned question category before primary results became available. Both models answered each question twice in both conditions. One answering process ran at a time, from 16:26:15 through 16:34:01 Eastern. Every session had a fresh agent, began by searching for its question verbatim and had the same four-call allowance. Each question/model pair ran in both orders. All 32 attempts completed and all 16 paired comparisons were available. [Sampling and crossover protocol](indexed-serial-timing-protocol.md)

| Reader | Supported, ordinary → automatic | Factually correct, ordinary → automatic | Median wall time, ordinary → automatic | Median paired difference | Automatic faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| GPT-6 Luna | 6/8 → 4/8 | 7/8 → 4/8 | 13.20 → 11.35 s | −1.13 s | 5/8 |
| GPT-6.2 Sol | 7/8 → 6/8 | 7/8 → 6/8 | 14.24 → 12.81 s | −1.94 s | 6/8 |
| Combined | 13/16 → 10/16 | 14/16 → 10/16 | 14.01 → 11.57 s | −1.47 s | 11/16 |

The paired difference subtracts the ordinary session from the automatic session on the same question, repeat and model. Across the eight pairs in each order, its median was −1.44 s with ordinary first and −1.47 s with automatic first. Four deliberately chosen questions drive these figures. Repeats share the same source library, model families and provider environment, and independent model decisions can diverge even for identical tool responses.

| Question | Supported, ordinary → automatic | Verified tool calls, ordinary → automatic | Median paired difference | What actually changed |
| --- | ---: | ---: | ---: | --- |
| GSA ZIP 06059, FY2026 September lodging | 4/4 → 4/4 | 9 → 4 | −2.89 s | Automatic search delivered the exact ZIP row and header on the first call in every run. All eight answers reported **$138**. |
| GSA Seattle hotel occupancy tax | 4/4 → 4/4 | 9 → 10 | +0.36 s | The missing percentage was handled correctly. Both servers returned identical results for all 19 observed requests. |
| Census New Hampshire, July 2021 in the Vintage 2024 workbook | 3/4 → 2/4 | 8 → 4 | −2.69 s | Automatic search supplied four worksheet matches in one call, including the requested row and its header. Both indexed Luna answers reported C39’s **1,378,756**, citing D39. The correct D39 value is **1,387,677**. Sol used the correct cell in all four sessions. |
| Prose loan due date with competing rules | 2/4 → 0/4 | 15 → 16 | +1.21 s | The sources and other tool responses matched across both servers for all 32 attempted requests on all eight realized trajectories. Independent follow-up and reading decisions varied. |

All 75 successful tool results reconstructed exactly against the frozen sources. One additional request exceeded the session allowance. Replaying each recorded sequence under both modes identified 16 changed search packets: the eight actual opening queries for the ZIP question and the eight for Census. Every other realized request produced the same outcome under the other server when given the same preceding requests. Two independent blind reviewers graded each session. Three cases required a third adjudicator, for 67 verified judge receipts. Replay by question and request

## Input, cache and local serving time

| Reported native usage across 16 completed answers per mode | Ordinary | Automatic rows |
| --- | ---: | ---: |
| Input tokens including cached input | 1,282,672 | 1,167,188 |
| Cached input tokens | 1,082,496 | 934,784 |
| Input minus cached tokens | 200,176 | 232,404 |
| Output tokens | 5,476 | 5,083 |
| Verified tool calls | 41 | 34 |

Total input fell by 9.0%, while uncached input rose by 16.1%. Cache occupancy varied across sessions, including within a question/model pair. These are provider-reported tokens in native sessions using included Codex quota. They do not establish a dollar saving. Azure requests were zero. [Raw usage and paired deltas](../../records/local-context-indexed-serial-timing-20261203.json)

The independent offline replay built the 54-document general search index in **2.13 s** for ordinary and **2.09 s** for automatic mode. Its median warm successful tool call took **0.418 ms** and **0.496 ms** respectively. Native wall time includes process startup, local retrieval, tool transport and model work. The native event stream supplies no isolated provider-duration counter. These local replay measurements used warmed operating-system caches on a shared development machine. The separate [ingest-once durable identifier server](native-key-projection.md) has its own startup and transport measurements.

The observed improvement that preserved accuracy here is specific: a high-confidence identifier question could finish after one row-and-header lookup. The Census case shows a different requirement. Even with the right sources visible, the reader has to bind a particular year’s printed column to a particular value. Row coverage and answer accuracy therefore need separate checks.

Summarize the archived sessions without contacting a provider:

~~~sh
.venv/bin/python demo/source_context/evaluation/summarize_indexed_serial.py \
  records/local-context-indexed-serial-timing-20261203.json
~~~
