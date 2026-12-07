# Automatic row recovery on two fresh libraries

The conservative automatic reader delivered **zero additional source rows** on all 20 opening questions and every subsequent query. The compact reader already had the selected row on all four openings that satisfied the composite-field rule. Three opening packets lacked one keyed fact each. One question supplied a country name and a year without the year column label, leaving too many rows for the country alone. Another compared two countries, and the third asked about an absent observation year. None triggered an addition.

| Fresh paired outcome | Luna compact | Luna automatic | Sol compact | Sol automatic |
|---|---:|---:|---:|---:|
| Questions | 20 | 20 | 20 | 20 |
| Opening packets with every keyed fact | 17 | 17 | 17 | 17 |
| Final packets with every keyed fact | 17 | 17 | 19 | 18 |
| Final Gapminder packets with every keyed fact | 7/10 | 7/10 | 9/10 | 8/10 |
| Final mileage packets with every keyed fact | 10/10 | 10/10 | 10/10 | 10/10 |
| Final keyed facts available | 22/25 | 22/25 | 24/25 | 23/25 |
| Model turns | 24 | 25 | 23 | 23 |
| Input tokens | 332,321 | 330,734 | 348,137 | 347,867 |
| Output tokens | 1,386 | 1,300 | 1,327 | 1,246 |
| Median elapsed time per question | 4.20 s | 4.69 s | 4.69 s | 4.52 s |

All 40 paired opening prompts were byte-identical. Comparing all prompt bytes, schemas, search actions and final action types, 17/20 Luna histories and 18/20 Sol histories matched. Counting the final answer wording as well, 3/20 Luna and 4/20 Sol histories were byte-identical. One additional Sol pair ended in identical wording after different searches. Both readers returned identical evidence views for each individual query replayed on the same history. Differences in follow-up queries, citation use, grades and provider usage reflect repeat-run variation in this sample. The held-out questions provide no estimate of a benefit on cases where the automatic rule actually adds a row.

All 80 answer trajectories and 95 provider turns replayed offline. Every referenced alias reopened in a separate reader. All 95 calls passed the subscription guard, which reported 11–12% usage in the available window. One Luna request recorded a WebSockets-to-HTTPS transport fallback and completed on that attempt. No native tool action was observed. Timing was measured concurrently with other subscription jobs.

The method was frozen before inspection of the fixtures, and its SHA-256 is `2c5ae6ff9794c51b4294854e21059be5c76e229a615abb84a4d9fec49ab1d9f5`. The independent source lock is `913fd3251f5ed92d1f57a7853290ca82d202e3d70f84ae3089b16ff1b9f8370b`. The ordinary compact reader retains its existing automatic identifier behavior. This extension broadens recognition to explicit printed fields, supports up to four same-row constraints, and adds only missing headers and rows from a single table with at most three matches and a 3,500-byte serialized source-and-label allowance. Four synthetic tests exercise positive additions, literal IDs and units, ambiguous tables, hard byte limits and the public MCP representation. See the [protocol](protocol.md) and receipts, traces and paired history comparisons.
