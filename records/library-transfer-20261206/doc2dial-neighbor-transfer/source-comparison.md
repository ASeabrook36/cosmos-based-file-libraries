# What changes when government guidance is indexed by authored section?

The first library pair contains 32 original questions about Social Security and veterans’ benefits. The second pair contains 32 original questions about NY motor vehicles and federal student aid. Each question has a different source article. There are 168 articles across the four libraries. Every reader searches the entire active library and can return up to 300 tokens of original source text and citation labels. The search model, filenames, hybrid ranking, crop rule and citation format are shared. [Study design](../doc2dial-agency-replication/protocol.md) · Public source replay

| How the library is indexed and opened | All official answer passages exposed, Social Security / VA (32) | All official answer passages exposed, DMV / student aid (32) | Average tokens shown, both sets | Warm local search median / 95th percentile |
|---|---:|---:|---:|---:|
| Rank authored sections directly | 25 | 17 | 296 | 8.8 / 30.6 ms |
| Rank passages with the exact section-size distribution and shifted boundaries | 22 | 17 | 297 | 8.4 / 51.2 ms |
| Rank ordinary 125-token passages | 24 | 22 | 282 | 7.6 / 24.8 ms |
| Open a 125-token passage and its best immediate neighbor | 21 | 19 | 275 | 7.8 / 33.0 ms |
| Open a 190-token passage and its best immediate neighbor | 19 | 17 | 299 | 8.8 / 32.2 ms |
| Rank 500-token passages and crop the oversized hit | 9 | 6 | 299 | 7.4 / 32.9 ms |

The 500-token hit often exceeds the entire response allowance. Its fallback centers the returned slice on the best overlapping 500-token passage, which can be the same hit. Ordinary short-passage comparisons are more informative about the contribution from boundaries.

With the correct article supplied, short passages exposed all the designated evidence on 23/32 new questions, versus 16/32 for authored sections and 20/32 for the two nearby-passage readers. With the full library in scope, authored sections ranked the correct article first on 30/32 new questions, compared with 28/32 for 125-token passages. The higher file-selection rate still left five fewer fully covered answers. On the new questions, 26/32 complete governing sections fit in the allowance, compared with 31/32 in the original set. Source ranges, file ranks and evidence geometry

As a second check we clipped each pair of actual returned responses to the shorter rendered length and recomputed every affected source line locator. At that matched length, authored sections and ordinary 125-token passages both covered 24/32 original questions. On the new set the comparison remained 17/32 versus 22/32. Against 125-token passages with their neighbor the figures were 24 versus 21 on the original set and 17 versus 18 on the new set. These are exposure scores. The answer trial used the original capped packets. Paired length-matched evidence

With a 900-token allowance, authored sections exposed all designated evidence on 60/64, ordinary 125-token passages on 58/64, those passages with their best neighbor on 58/64, and 500-token passages on 49/64. At 5,500 tokens, authored sections and both 125-token controls reached 64/64. The largest separation occurs where the ordinary window itself exceeds the available reading budget. All three collection budgets and both scopes

All 1,536 timed searches produced the exact frozen ranges. Each query got a fresh local embedding and used a warmed in-memory hybrid index on a shared host. Across 168 files, their dedicated persisted indexes occupied 3.44 MB for authored sections, 3.54 MB for 125-token passages, 2.78 MB for 190-token passages and 2.12 MB for 500-token passages. Cold indexing totaled 17.7 s, 17.8 s, 21.8 s and 18.7 s, respectively, across the four independent libraries. Neighbors reuse the passage index. Every reader also has access to the same 500-token locator when an oversized range needs cropping. [Independent query timings](query-cost.json) · Cold-build counts and actual storage

The source marks come from the two original human dialogue turns. A reviewer checked all 64 question/mark/reply triples before grading. Judgments of usable marked support were 17/32 on Social Security / VA and 14/32 on DMV / student aid. A second blinded reviewer independently accepted 11/32 on the new set. The independent wording reviews classified 23/64 questions as anchored, 33/64 as ambiguous and eight as requiring supplied context. All 64 remain in the primary comparison. Original independent wording and source audit · New independent audit

The original articles, queries and full-text revisions are distinct across the four libraries. Two new DMV articles about obtaining and renewing a commercial driver license share paragraphs on residency and suspensions. Their questions ask about scheduling a road test and where to renew, and their designated answer text differs. The two articles are tracked together in the sensitivity check. Repeated text and original titles
