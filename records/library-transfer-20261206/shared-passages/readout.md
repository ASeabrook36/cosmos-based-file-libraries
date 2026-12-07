# Where is a model reading the same wording twice?

We reopened the exact source characters returned by ordinary search and counted a repeated run only if at least 24 consecutive words and 100 characters appeared verbatim at a different source address. No opening counted two copies of the same physical location. The table shows how many questions could save at least 5% of the actual response before charging for a pointer back to the first copy.

| Source collection | Original questions | Ordinary passages | Passages with neighbors | Mean duplicated tokens in an ordinary response |
|---|---:|---:|---:|---:|
| Mixed conversations | 160 | 4 | 4 | 2.5 |
| Encyclopedia claims | 64 | 0 | 0 | 0 |
| Mixed file libraries | 96 | 5 | 4 | 6.9 |
| Scientific papers | 64 | 0 | 0 | 0 |
| Government articles | 64 | 0 | 0 | 0 |
| Legal revisions | 24 | 22 | 17 | 599.5 |
| Software revisions | 24 | 19 | 19 | 660.4 |

The five non-version collections had nine qualifying ordinary questions out of 448. The version collections had 41 out of 48, all 41 still qualifying after charging eight hypothetical tokens for each repeated run. Those openings allowed 1,900 tokens. The five other studies used 300 or 900. They also differ in subject, scope and the composition of each library. Use these frequencies to characterize these experiments; customers with different proportions of revisions, quoted threads or shared templates may see different rates.

The two version collections passed the predeclared threshold for testing a reader that quotes repeated text once and preserves each revision's citation. A further 80 attribution questions and 48 row-focused claims were intentionally enriched and kept outside the natural comparison. The full record includes these cohorts, normalized-matching sensitivity and every pair of underlying coordinates. [Frozen decision rule](../../../demo/library_transfer/shared_passages/protocol.md) · [Results](results.json) · Source addresses
