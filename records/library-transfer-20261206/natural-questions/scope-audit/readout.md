# Which article did the reader select?

The original global fine-passage selector returned the designated article first for all 128 questions, including 16 whose annotators could not find an answer. The benchmark starts from Google search queries paired with Wikipedia landing pages. The 64 additional articles per original library were sampled in stable hash order from the same source shard. Selection preserved distinct titles and did not intentionally match the user’s topic. Document identity and answerability are different measurements.

All 256 original files reproduce byte-for-byte from the publisher’s article tokens. Their file names consist of a constant prefix and an 18-character content digest. The retriever appends the original page title when indexing every fine passage. Its first lookup ranks every file from the unaltered question text. A separate map containing the publisher’s file identity is used only for the supplied-file arm. The stored first-file prediction is made before that map is consulted.

The exact typed query occurred somewhere in its original library on 0/128 questions and in its target article on 0/128. Removing punctuation and case yielded 2/128 in the target page, including 1 matching an entire title. The normalized target title appeared inside 42 queries. In 95/128 questions, at least one non-stopword from the query occurred in the target title and in no other title in that library.

## Complete source and short spans at 900 tokens

Each entry lists the number of complete human long-evidence passages, then the number of questions with all short-answer spans from at least one accepted annotation.

| Scope | Reader | Panel A long, short | Panel B long, short | Both long, short |
| --- | --- | --- | --- | --- |
| library | blocks | 37/56, 35/52 | 33/56, 29/49 | 70/112, 64/101 |
| library | shiftedBlocks | 16/56, 26/52 | 16/56, 26/49 | 32/112, 52/101 |
| library | fixed500 | 33/56, 35/52 | 33/56, 33/49 | 66/112, 68/101 |
| library | nearby | 32/56, 34/52 | 33/56, 35/49 | 65/112, 69/101 |
| selected | blocks | 38/56, 39/52 | 38/56, 33/49 | 76/112, 72/101 |
| selected | shiftedBlocks | 20/56, 32/52 | 20/56, 28/49 | 40/112, 60/101 |
| selected | fixed500 | 32/56, 34/52 | 32/56, 33/49 | 64/112, 67/101 |
| selected | nearby | 31/56, 35/52 | 32/56, 36/49 | 63/112, 71/101 |

## Does harder competition change file routing?

The wider title-only catalogue contains 2,147 distinct normalized article titles from the two official shards. BM25 receives the same query in both the original and broader title catalogue. A second test injects the three highest-scoring other titles per question as real, full articles. All questions within each panel share the resulting expanded library. Human labels enter only after retrieval.

| Group | Selector | Questions | Designated file first | Designated file in first five |
| --- | --- | --- | --- | --- |
| all | allTitles | 128 | 87 | 101 |
| all | expanded/bm25Body | 128 | 115 | 128 |
| all | expanded/bm25WithTitle | 128 | 118 | 128 |
| all | expanded/hybrid | 128 | 124 | 128 |
| all | localTitles | 128 | 104 | 108 |
| all | original/bm25Body | 128 | 125 | 128 |
| all | original/bm25WithTitle | 128 | 128 | 128 |
| all | original/hybrid | 128 | 128 | 128 |
| article-null | allTitles | 16 | 12 | 12 |
| article-null | expanded/bm25Body | 16 | 16 | 16 |
| article-null | expanded/bm25WithTitle | 16 | 16 | 16 |
| article-null | expanded/hybrid | 16 | 16 | 16 |
| article-null | localTitles | 16 | 13 | 13 |
| article-null | original/bm25Body | 16 | 15 | 16 |
| article-null | original/bm25WithTitle | 16 | 16 | 16 |
| article-null | original/hybrid | 16 | 16 | 16 |

Body text also resolves topics that the title search misses. The examples use the first stable question ID in each group where the target fell outside the five best title matches and ranked first with keywords from the original passage text.

| Article label | Matching questions | Example question | Designated article |
| --- | --- | --- | --- |
| short | 14 | what is loihi and where does it originate from | Lōʻihi Seamount |
| null | 3 | who was the first missionary out of jerusalem | Church of Antioch |

| Panel | Library | Files | Fine passages | Newly embedded | FTS MB | Vector MB | Local build seconds | Median hybrid-search ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | original | 128 | 7250 | 0 | 8.83 | 11.14 | 2.1 | 7.3 |
| A | expanded | 288 | 15453 | 7959 | 19.42 | 23.74 | 223.1 | 21.55 |
| B | original | 128 | 6446 | 0 | 8.72 | 9.9 | 2.0 | 7.13 |
| B | expanded | 280 | 14948 | 8168 | 19.22 | 22.96 | 229.0 | 11.35 |

## Changes in selected file

| Question | Designated article | Expanded reader’s first article |
| --- | --- | --- |
| who is the most losing team in nfl history | NFL win–loss records | Super Bowl |
| who did the astros play last time they were in the world series | 2005 World Series | Houston Astros |
| what is the minimum wage in france per hour | List of minimum wages by country | Minimum wage in the United States |
| who has won the most superbowls as a player | Super Bowl ring | Major League Baseball Most Valuable Player Award |

The page-identity metric accepts one normalized original title. Another page can answer a user’s question. The published null label applies to the designated historical page. No generated answers were used. The original two-panel native threshold was not reached, so the reserved answer trial used zero native sessions.
