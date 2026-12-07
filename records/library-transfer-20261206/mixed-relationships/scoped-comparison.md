# Do source links help after a user has selected a file or table?

The 96 original questions span two disjoint mixed test libraries. Forty questions start on an original table. All five readers can search that table and the text of the sources its cells link to. The other 56 questions start on exactly one supplied file revision. Every permitted source has the same bytes as in whole-library search. The common scorer checks all cited spans against those originals. Twelve stories lack published evidence offsets, and one article has a null annotation. The source metric retains those 13 in the workload and reports its 83 scorable questions separately.

The known-table scope contained 9–121 files including its original table. Full and scoped search reused the same vectors, cutoffs, question wording, citation renderer and two token limits.

| Scope | Group | Cap | Questions | Scorable | Guard joined | Flat | Nearby | Independent units | Always linked | Guarded | Mean guarded tokens | Median guarded ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| whole-library | all | 900 | 96 | 83 | 34 | 26 | 30 | 26 | 21 | 33 | 898.7 | 10.22 |
| whole-library | all | 1900 | 96 | 83 | 34 | 36 | 33 | 42 | 28 | 43 | 1899.5 | 13.88 |
| whole-library | enriched-links | 900 | 40 | 40 | 33 | 6 | 7 | 7 | 21 | 13 | 899.0 | 12.19 |
| whole-library | enriched-links | 1900 | 40 | 40 | 33 | 8 | 7 | 14 | 28 | 15 | 1899.6 | 17.95 |
| whole-library | without-link-enrichment | 900 | 56 | 43 | 1 | 20 | 23 | 19 | 0 | 20 | 898.5 | 7.62 |
| whole-library | without-link-enrichment | 1900 | 56 | 43 | 1 | 28 | 26 | 28 | 0 | 28 | 1899.5 | 9.76 |
| scoped | all | 900 | 96 | 83 | 40 | 35 | 38 | 37 | 25 | 45 | 825.5 | 4.85 |
| scoped | all | 1900 | 96 | 83 | 40 | 46 | 52 | 52 | 31 | 56 | 1608.9 | 6.5 |
| scoped | enriched-links | 900 | 40 | 40 | 40 | 8 | 8 | 10 | 25 | 18 | 898.0 | 5.67 |
| scoped | enriched-links | 1900 | 40 | 40 | 40 | 13 | 18 | 19 | 31 | 23 | 1885.8 | 9.28 |
| scoped | without-link-enrichment | 900 | 56 | 43 | 0 | 27 | 30 | 27 | 0 | 27 | 773.8 | 3.41 |
| scoped | without-link-enrichment | 1900 | 56 | 43 | 0 | 33 | 34 | 33 | 0 | 33 | 1411.1 | 2.82 |

A source link is an additional access path for a table. The single-file ordinary cases have no eligible cross-file pair, so the guarded reader returns the identical conventional flat packet in all 56. Opening the known ordinary file can still help every policy by removing competing files. Unconditional links alone yield no evidence on these ordinary files.

| Scope | Group | Cap | Control | Scorable | Guard wins | Guard losses | Net points | 95% interval |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| whole-library | all | 900 | flat | 83 | 8 | 1 | 8.4 | [2.41, 15.66] |
| whole-library | all | 900 | nearby | 83 | 7 | 4 | 3.6 | [-3.61, 12.05] |
| whole-library | enriched-links | 900 | flat | 40 | 8 | 1 | 17.5 | [5.0, 32.5] |
| whole-library | enriched-links | 900 | nearby | 40 | 7 | 1 | 15.0 | [2.5, 30.0] |
| whole-library | without-link-enrichment | 900 | flat | 43 | 0 | 0 | 0 | [0.0, 0.0] |
| whole-library | without-link-enrichment | 900 | nearby | 43 | 0 | 3 | -7.0 | [-16.28, 0.0] |
| scoped | all | 900 | flat | 83 | 10 | 0 | 12.0 | [6.02, 19.28] |
| scoped | all | 900 | nearby | 83 | 10 | 3 | 8.4 | [0.0, 16.87] |
| scoped | enriched-links | 900 | flat | 40 | 10 | 0 | 25.0 | [12.5, 40.0] |
| scoped | enriched-links | 900 | nearby | 40 | 10 | 0 | 25.0 | [12.5, 40.0] |
| scoped | without-link-enrichment | 900 | flat | 43 | 0 | 0 | 0 | [0.0, 0.0] |
| scoped | without-link-enrichment | 900 | nearby | 43 | 0 | 3 | -7.0 | [-16.28, 0.0] |

Intervals resample original question-file pairs. The linked-table cases were deliberately selected for source-link opportunities. These fractions describe the tested mixture and are not a prevalence estimate for customer file libraries. The comparison measures what source text was retrieved. Its scoped sensitivity used zero native answer calls.
