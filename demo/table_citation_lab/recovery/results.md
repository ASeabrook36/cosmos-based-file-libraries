# Explicit table lookup on the NOAA and Palmer questions

Sol selected `lookup_table_rows` on four Palmer questions. Each request returned one row and its original header. An independent coordinate check reopened all four. The rows supplied five previously missing fact keys. Sol used ordinary search once on NOAA to recover the remaining missing fact. All 20 final Sol packets contained the keyed evidence. Luna selected ordinary search three times and never chose the new action. Its final packets contained the keyed evidence for 18 of 20 questions.

| Recovery outcome | GPT-6-Luna | GPT-6.2-Sol |
|---|---:|---:|
| Questions | 20 | 20 |
| Opening packets with every keyed fact | 15 | 15 |
| Opening facts available | 21/27 | 21/27 |
| Lookup calls | 0 | 4 |
| New keyed facts delivered by lookup | 0 | 5 |
| Ordinary follow-up searches | 3 | 1 |
| Final packets with every keyed fact | 18 | 20 |
| Paired compact-control packets with every keyed fact | 17 | 19 |
| Final keyed facts available | 25/27 | 27/27 |
| Paired compact-control final keyed facts | 24/27 | 26/27 |
| Final NOAA packets with every keyed fact | 10/10 | 10/10 |
| Final Palmer packets with every keyed fact | 8/10 | 10/10 |
| Physical model turns | 23 | 25 |
| Provider input / output tokens | 306,244 / 1,468 | 381,930 / 1,617 |
| Median elapsed time per question | 4.56 s | 4.95 s |

The primary compact opening matched exactly in every pair. Luna gained one complete NOAA evidence set through an ordinary search. Sol gained one complete Palmer evidence set through lookup. On the other three lookup cases, the compact control ultimately retrieved the required evidence through ordinary search. Each model had one evidence gain and zero losses relative to its paired control.

The count of delivered facts uses the primary trial's quote-and-document keys. Full answer correctness and citation support were graded separately. All 40 answers completed and all referenced short aliases resolved. The trial replayed every input hash, output decision and provider event. The 48 runtime event streams contained only agent-message items. The quota guard ran before each of the 48 physical calls and reported 10–11% used in the available window. Other subscription runs overlapped this trial. Concurrent timing and cached-token totals are descriptive.

The MCP operation accepts one to four printed column names, each with one to eight alternative string values, plus optional document and header-line scope. It returns complete original header/row pairs, short citations with durable bindings, an exact match count for eligible tables, and continuation data. Duplicate or blank header labels and native projections are ineligible. Field recognition, scope recognition and a genuine zero-match result have distinct statuses. Each page supports up to eight rows and 12,000 serialized source bytes. The reader reports oversized omissions. Negative answers remain limited to compatible indexed tables in the snapshot.

The reader, runner and instructions were frozen before inspecting the holdout inputs or answers. The SHA-256 freeze is `1ab3ce3f43afd72313e61e59acdcc0d0afe8275c79472b31daaa17771a277e92`. See [the frozen protocol](protocol.md) and the per-tier receipts and traces. Run `python -m fli_demo.table_evidence_lookup_mcp --corpus DIRECTORY` to serve it over stdio.
