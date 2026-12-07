# Evidence: why the design is what it is

*Version 1.6, 2026-10-28: E2–E20 corrected against the source project's evidence pack (E57); Microsoft's support status re-checked (E58); N2, N3, N5, N6, N10 updated; E56 (hybrid routing investigated). Version 1.5, 2026-10-26: E39 records immutable publication, vision checkpoints and chart/OCR hardening with real Azure fault checks. Version 1.4, 2026-10-23: E32 records the spelling fix running live. Version 1.3, 2026-10-23: E32 records the response to vocabulary drift (spellings mapped at parse time). Version 1.2, 2026-10-23: E33 (an unparseable file is not called encrypted). Version 1.1, 2026-10-23: E32 (retag cost, proposal accuracy and vocabulary drift, measured); E31 observed live; N14 narrowed. Version 1.0, 2026-10-23: E31 (proposals never overwrite or fail a document); N14. Version 0.9, 2026-10-23: E28 extended to metadata updates (`retag`). Version 0.8, 2026-10-23: E30 records the Phase 3 live check, which observed underfill reaching an empty result. Version 0.7, 2026-10-23: E28 extended to ingest (a replacement's write may not be visible yet); E30 (replacement: one original per generation, a generation number never reused, underfill reported). Version 0.6, 2026-10-23: E28 (deletion must be retryable, and the worker must not trust its first read); E29 (bound what one document can cost); N13. Version 0.5, 2026-10-22: E27 (hybrid search routed by partition key does not rank); E21 and E24 corrected. Version 0.4: E26 (search visibility). Version 0.3: Phase 0 measurements added.*

Most decisions in `spec.md` rest on measurements from earlier work on these Cosmos features, made on live Azure in 2026. That work built a retrieval index in which each owner (a person) had their own body of content, and every search named whose content to search. That is structurally this project's problem: an owner there plays the role a library plays here. The numbers are recorded here so this repository stands on its own.

**Grades**

- **Measured:** from runs against live Cosmos.
- **Vendor:** Microsoft documentation or a Microsoft engineering response.
- **Inference:** reasoning from measured or documented behaviour, not itself tested.

**About the source measurements** (corrected 2026-10-28, E57)

- **Corpus:** about a million public reference abstracts from an established information-retrieval benchmark, embedded with `text-embedding-3-large` at 3,072 dimensions. **One "chunk" is one whole abstract.** Owners, content types and dates are **synthetic** labels from a seeded generator. These were not workplace documents, and nothing measured image descriptions.
- **Queries never supplied a partition key.** Owner and type were `WHERE` filters, and the shard value was an equality filter. So the source measurements do not exercise partition-key routing. This project's own routed searches (Phase 0, Phase 1, E56) are the only measurements of that path.
- **Every container sat on one physical partition** of a single-region serverless account.
- Python `azure-cosmos`; the version was not recorded per run.
- Layout comparisons used **one build per candidate and one execution per search**. Repeat and build-to-build variation was measured only for the quantizer comparison (E6).
- Sharded DiskANN, on which every owner-sharded result depends, and the spherical quantizer are **public preview** (E58).

**About the Phase 0 measurements**

Entries marked *Phase 0* come from this project's own canary (`scripts/canary.py`), run on 2026-10-22 against a freshly deployed serverless account with exactly the `cosmos/*.json` containers. The records are `records/canary-20261022T185556Z.json` (failed: it searched before the index engaged) and `records/canary-20261022T201837Z.json` (passed).

- Corpus: two public company annual reports (PDF), 1,500 chunks and 571,623 tokens, embedded with `text-embedding-3-large` at 3,072 dimensions.
- One library: the whole container was 1,500 vectors.
- Queries: 20 vector-only and 20 hybrid searches, each a real sentence taken from the corpus.

## Decisions

### E1. A library is a value in the data, not a service object · Vendor

Azure AI Search allows 50 indexes per service on S1, 200 on S2 and S3, and 1,000 per partition (3,000 per service) on S3 HD. One index per library therefore caps the number of libraries.

Cosmos has the same kind of limit for its equivalent object: 500 databases plus containers per account, which Microsoft says cannot be increased. A container per library would move the ceiling, not remove it. Values stored on records are not counted against any quota.

Sources: [Azure AI Search service limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity); [Azure Cosmos DB service quotas](https://learn.microsoft.com/en-us/azure/cosmos-db/concepts-limits).

### E2. Shard the vector index on the field every search names · Measured

A vector index shard key (`vectorIndexShardKey`) makes Cosmos build a separate DiskANN graph per value, so a search that names the value searches only that graph.

On the same personal-content corpus (E3), a vector index sharded by document type only was compared with one sharded by document type plus owner. Under each of five **assumed** traffic mixes, the owner-sharded layout scored faster and much cheaper, for a little recall:

| | Type only | Type + owner |
|---|---|---|
| Latency decision score (mix-weighted) | 143–295 ms | 97–127 ms |
| RU decision score (mix-weighted) | 407–1,063 RU | 54–69 RU |
| Recall@10 against exact search, one owner and one type | 0.9923 | 0.9907 |

Recall for the owner-sharded layout was at most 0.0017 below type-only on any of the four query kinds, multi-owner kinds included.

*Corrected 2026-10-28 (E57).* The two score rows are **not observed 95th percentiles**. Each is an average of per-query-kind p95 values, weighted by assumed traffic shares; "latency" is the slowest leg's server execution time. They are scores for a decision rule, from **150 queries, one build per layout and one execution per search**. Two analysis choices were revised after the results were seen (with the administrator's approval), and the source records that **under the original analysis the layout verdict reversed**. Both analyses are kept in the source project. Earlier versions of this entry and of the README called these figures p95 latency and cost.

**This project shards on library alone, not type plus library. That is an inference** (Not proven, N2).

### E3. Many owners in one container · Measured

The tested container held **599,996 chunks across 2,003 owners**: 2,000 ordinary owners and three large ones of 10,000, 30,001 and 100,003 chunks.

- The ordinary owners held from 11 to 3,977 chunks: median 74, 90th percentile 422.
- The large owners were made by **relabelling** about 140,000 existing chunks away from ordinary owners.
- Owners and types are synthetic, and each chunk is a whole abstract (see "About the source measurements").

That resembles an organization with 2,000 personal agents plus a few large shared libraries. E2's results come from this corpus.

**Within that one container, cost rose modestly with the size of the searched slice** (one owner, one type; one execution each; computed by the source project from its per-search records):

| Slice size (chunks) | Searches | RU median / p95 |
|---|---:|---|
| under 200 | 143 | 4.3 / 7.4 |
| 1,000–4,999 | 150 | 13.9 / 19.4 |
| 20,000+ (one owner) | 150 | 21.6 / 26.7 |

**Inference, not measured:** because each search here names one library, and the library is both the first partition-key level and the shard key, a search is routed to the partitions holding that library and searches one graph, so its cost should track that library's size, not the number of libraries. **The number of owners was never varied** with an owner held fixed, so nothing has tested the "not the number of libraries" half.

*Corrected 2026-10-28 (E57).* This entry said the earlier corpus had 600,000 chunks and 2,000 owners sized "43, median 95, 90th percentile 539, largest 4,957". Those sizes describe the source project's million-chunk corpus **before** the relabelling, not the tested container. It also said a search "reaches one partition": the source queries never supplied a partition key, so that was never measured there. This project's own routed vector searches (8–16 RU on a 5,535-chunk library, Phase 1) are the only measurement of the routed path.

### E4. One query per library, never an `IN` list across libraries · Measured

One query with an `IN` list over nine shard values cost 71,699 RU. The same search as nine separate queries, one per value, cost 225 RU in total: about 320 times cheaper. Cosmos scanned instead of routing to the shard graphs. This was a single diagnostic (one query vector, one execution), not a claim about every future optimizer.

*Corrected 2026-10-28 (E57).* The nine values were **content types**, on a million-chunk container sharded by type only. An `IN` list over owner (here, library) values was never tested. The rule is kept on this one diagnostic.

### E5. The library is always supplied by the server · Measured

On a 112,000-vector type-sharded container, a query that omitted the shard value scanned the whole container for 7,812 RU, on both synthetic and real embeddings. **On real embeddings the scoped query cost 26–28 RU (about 280–300 times less).** On the million-chunk container the same omission cost 57,200 RU and read every document.

**Those full-container scans were priced by the whole container.** E59 reproduced that growing cost on the library-sharded layout. The direct comparison in E68 shows why this must be qualified by layout: its unsplit global control used DiskANN and retrieved 50 documents instead of scanning every row. Omitting scope therefore does not imply the same cost penalty on every vector-index layout. Library isolation remains mandatory regardless of cost: the platform binds the library to the tool, and the index puts it in every query.

*Corrected 2026-10-28 (E57).* This entry said "about 35 RU with it, roughly 220 times". Those are synthetic-random-vector figures; the real-embedding figures above replace them.

### E6. Spherical quantizer, not product · Measured (preview feature)

- Recall@10 was 0.0047 higher than with product quantization (about half a point), at equal cost, across three builds of each. That missed the source project's pre-registered 0.01 bar; spherical was chosen on equivalence, stability and the small-scope result below.
- Results churned about half as much on repeated identical searches: 4.5–4.9% of queries changed their top 10, against 8.0–11.5%.
- **Small scopes:** where a scope held only 3–10 documents **in total** (an owner filter inside a type shard, on a type-only layout), the product-quantized build returned 2–9 of them on 1,830 searches, and the spherical build returned every one. A product full of small personal libraries resembles this case. Product quantization was never tested on an owner-sharded layout, so whether it misses there is unknown.
- *Corrected 2026-10-28 (E57):* "3–10 relevant documents" read "3–10 documents in total".
- Spherical is a public-preview setting. Product quantization is generally available and is the fallback.

### E7. float16 vector storage · Measured

Against otherwise identical float32 builds:

- storage was 46% lower;
- recall@10 was equal: 0.980 against 0.980 on the main search kind, within 0.001 on the others;
- total query cost across the whole battery was about 41% lower.

These builds were queried with the E8 query path.

*Corrected 2026-10-28 (E57).* The 41% is a whole-battery total on a million-chunk, type-sharded container. **Index-served searches cost about the same** at float16 and float32 (median about 25–27 RU against about 26); by inference the saving came from the scan-type searches in the battery. On owner-sharded builds, float16 together with `indexingSearchListSize` 300 gave only 1–4% fewer RU, with a p95 about 6 ms slower on the personal container; that run changed two settings at once. float16 was adopted on one build. Storage at float16 was **measured at 9.62 GB per million chunks**.

### E8. Query the float16 index with a float16 query vector · Measured

Declaring the query vector as `float32` against a float16 index made Cosmos scan instead of using the index: about 4,789 RU per query, reading the whole population.

The fix:

1. Round the query vector to float16.
2. Set values smaller in magnitude than 2⁻¹⁴ (float16's subnormal range) to 0. The service returns null scores, with no error, for a float16 query that contains one, and every one of the source benchmark's 467 queries held 3–22 such values (E57). Zeroing them moves cosine similarity by less than 10⁻⁶.
3. Declare `{'dataType': 'float16'}`.

With that change, the same searches cost about 25 RU and read about 0.06% of the population.

*Phase 0* confirmed it on this configuration. With the index engaged, the float16 path cost 14.9–15.5 RU and read 50 of 1,500 chunks. The same search declaring `float32` still read all 1,500 at 113.8 RU, the cost of brute force.

An earlier rule said to declare `float32` for the query vector, because omitting the declaration returned no scores. That rule is wrong for float16 indexes. `src/fli/query.py` implements the correct path and refuses the wrong one.

### E9. `indexingSearchListSize` 300 · Measured (narrowly)

This is a build-time setting for how widely DiskANN explores while building its graph. At 300 instead of the default 100:

- recall rose by 0.0086, an interval that straddles a 0.01 decision bar;
- no query-cost penalty was measured.

It was measured with the product quantizer only, never with spherical or float16. A build at 500 was unstable and is not used.

### E10. Writes are the expensive side; pace them · Measured

- About 91 RU per chunk written on a float32 DiskANN container with full text, against about 73 RU without the text field. The text field **and** its full-text index together add about 24% over the cost without them (about 20% of the total); they were not measured separately. That is about $23 per million chunks on serverless.
- **Two separate measurements, not one fact:** loading with two writers per container sustained about 22 chunks per second; and a separate probe on documents **without** the text field found a ceiling near 1,785 RU/s (903, 1,771, 1,785 and 1,790 RU/s at 1, 4, 8 and 16 writers), about 36% of the documented 5,000 RU/s per serverless partition. 22 chunks per second at 91 RU is about 2,000 RU/s, above that ceiling, so the two came from different probes and document shapes and must not be quoted together.
- During bulk loads, about half of all requests were throttled (HTTP 429).
- *Corrected 2026-10-28 (E57):* this entry said "including about 24% for the full-text index" and presented 22 chunks per second and the 1,785 RU/s cap, "reached at about two concurrent writers", as one measurement.
- Searches share that ceiling. Hence the per-library queue lanes and the write caps in `spec.md` §7.

*Phase 0*, on float16 vectors with the full-text index:

- **About 144 RU per chunk written** (143.5 averaged over 1,499 upserts), not 91. That is about $36 per million chunks on serverless.
- **Two concurrent writers** sustained 26.7 chunks per second with no throttling.
- **Eight concurrent writers** were throttled hard enough to exhaust the SDK's own 429 retries (sub-status 3200) within about 100 writes. The SDK's retries are not enough on their own; the writer must cap concurrency for the whole container and retry 429s itself, honouring `x-ms-retry-after-ms`.

### E11. Storage per million chunks · Measured

About 17.9 GB per million chunks at float32, with text and the full-text index included, on the source project's million-chunk containers. At float16 it was **measured at 9.62 GB per million** (E7). *Corrected 2026-10-28 (E57):* this entry gave 9.7 GB as arithmetic; the measured figure replaces it. Both are whole abstracts as chunks, so a project's own chunk size changes them.

### E12. When the vector index is used · Measured

- Searches naming one shard value used the index at every shard size from 100 to 1,802 chunks, at a flat 7.4 RU; shards of 50 or fewer were read whole for 3.9–7.0 RU.
- Searches filtered on an ordinary field inside a type shard scanned at 997 matching documents and used the index at 1,197. Just above that switch an index-served filter cost **more** than a scan (119 RU against 89 at about 6% selectivity).
- These come from one run on a 32,873-chunk fixture with the product quantizer at float32, not this project's configuration.
- *Corrected 2026-10-28 (E57):* this entry quoted the probe's first run ("from 201 chunks up", "between 660 and 1,525"), which was re-run the same day with finer steps.
- Smaller scopes are scanned. E6's small-scope misses imply those scans compare compressed vectors rather than full-precision ones; this is an inference.
- Microsoft documents that DiskANN needs at least 1,000 vectors before the index is used. The shard result (index used from 100 chunks) suggests that applies per container rather than per shard, which is not documented.

*Phase 0*: with 1,500 vectors in one library, Cosmos's index-utilization report named the vector index it used as **`QuantizedFlat`, sharded on `/libraryId`**, not a DiskANN graph traversal. A search read 50 chunks for 15 RU, against 114 RU for brute force, with recall@10 of 1.0 against exact search (19 of 20 top-10 lists identical in order). This confirms the inference above: small scopes compare compressed vectors rather than walk the graph. At what library size Cosmos switches to the DiskANN graph is not yet measured (N11).

### E13. Leave `filterPriority` at its default · Measured

On the type-only layout, setting `filterPriority` to 0.5 or 1.0 dropped recall to 0.83 and 0.82. On the owner-sharded layout it was harmless. It has no measured benefit here.

### E14. Results vary slightly between identical searches · Vendor and measured

Each Cosmos replica builds its own DiskANN graph, and any replica may answer a query. Microsoft's DiskANN team confirmed this behaviour, gave about 95% recall as the working target, and Microsoft's vector-search documentation has described it since 5 August 2026.

It was first seen on synthetic random vectors, up to four distinct result sets per query. On real embeddings the variation was smaller: at most two result sets, all differences at ranks 5–10 (E57).

Two consequences for testing:

- Tests must measure recall against an exact-search reference, never assert fixed result lists.
- Randomly generated vectors are a worst case for every vector index and are not valid test data. Use real text and real embeddings.

Source: [Vector search in Azure Cosmos DB for NoSQL](https://learn.microsoft.com/en-us/azure/cosmos-db/vector-search).

### E15. Explicit indexing; partition paths included; never `/id/?` · Measured and Vendor

- By default Cosmos indexes every field, and the index can grow larger than the data.
- With the root excluded, partition-key paths are not indexed unless listed, and queries on them scan.
- A shard-key field must also be range-indexed, or any non-vector query filtering on it scans.
- An indexing policy that lists `/id/?` is accepted with HTTP 202, then the asynchronous operation fails with an explicit error ("overrides system property 'id'") and the container is never created. Tooling that ignores the `Azure-AsyncOperation` header sees only a timeout. Tested through the management plane only, on a hierarchical key ending in `/id`.
- *Corrected 2026-10-28 (E57):* this said "nothing reports it". The failure is reported, but only on the asynchronous operation.

Source: [Indexing policies in Azure Cosmos DB](https://learn.microsoft.com/en-us/azure/cosmos-db/index-policy).

### E16. Vector settings are permanent · Vendor

None of these can be changed in place:

- dimensions, data type and distance function;
- index type and quantizer;
- build settings;
- shard key.

A change means a new container plus a rebuild. This is why chunk text and original files are always kept.

Originals are therefore rebuild-critical. Blob soft delete keeps a purged original recoverable for 7 days, as Cosmos's continuous backup does for records, so the two can be restored together. The restore drill is Phase 5.

Source: [Vector search in Azure Cosmos DB for NoSQL](https://learn.microsoft.com/en-us/azure/cosmos-db/vector-search).

### E17. Prove each new container works at the data plane · Measured

An account that had accepted and served float16 vector containers later failed every float16 query with HTTP 500 ("Error converting value \"float16\" to type 'Microsoft.Azure.Cosmos.VectorDataType'"), and about 55% of writes failed. The stored policy still read back `float16`, and float32 containers on the same account were unaffected. A new account in the same region worked.

*Corrected 2026-10-28 (E57):* it happened **twice**, in June 2026 (after a Resource Health "Degraded" event) and October 2026, on different accounts. "Could not read the stored policy" was an interpretation of the error text. The cause is not established, and Microsoft has confirmed nothing.

A successful deployment is therefore not evidence of a working index. Every new container gets a write, read, vector-query and hybrid-query canary before use, and replacing an account is a normal recovery step.

### E18. Tags are filters, never keys · Inference from vendor rules

Partition keys cannot change after a record is written, and users re-tag documents. The earlier work kept every mutable or many-valued attribute out of its keys for the same reason. Here, tags are copied onto chunks and range-indexed instead.

### E19. Three separate time fields · Inference from design work

"Documents about Q4 2025" means the period a document covers, which is often not when it was written or uploaded. The earlier work found two problems:

- substituting one meaning of time for another silently drops the right documents;
- bulk-migrated files share meaningless creation dates.

Hence `period`, `authoredAt` and `uploadedAt` are distinct fields and filters, plus the `authoredAtSuspect` flag.

### E20. Searching across many libraries at once is a different design · Measured

On a layout sharded by owner, sweeping without naming owners was slow: sweep p95 of 8.5 seconds with one type named and 21.5 seconds with none, against 39–55 ms on a type-sharded layout. With no shard value to route to, owner-sharded sweeps scanned the container, at 5,700–27,900 RU. That was a 400,004-chunk, 450-owner shared-content container, from 20 queries. Up to five named owners, with a type named, ran as **five single-owner queries**: per-query p95 87 ms and 31 RU. Five owners in one request, or more than five, was untested.

*Corrected 2026-10-28 (E57):* this entry called 6.1–15.2 seconds a sweep p95. It is a mix-weighted decision score over all shared-content query kinds (E2), and the five-owner figure is five separate queries, not one request.

This project avoids the problem: agents choose libraries by description and search each through its own tool. Organization-wide search would need a second container.

### E21. Hybrid search runs; its quality is unmeasured · Measured (execution only)

Later evidence: [E67 completed quality pilot](hybrid-quality-results-20261103.md),
2026-11-03, measures source recall and reviewed answers in a separate fixed scope.
E21 below remains the historical execution-only observation.

Hybrid queries (`ORDER BY RANK RRF(VectorDistance(…), FullTextScore(…))`) executed successfully on a live account. RRF (Reciprocal Rank Fusion) merges the vector and keyword result lists by rank position rather than by score.

Their ranking quality was never measured. The local Cosmos emulator rejects `FullTextScore`, so hybrid can only be tested against a real account.

*Phase 0*: with the library as partition-key prefix, each hybrid search came back in a single HTTP response, charged 3.91 RU, retrieved 10 documents and reported no vector index used. That held for all 20 queries, whatever their terms. **Corrected in Phase 1 (E27): those searches did not rank at all.** They returned the first ten stored items. The constant cost and count were the symptom, not a property of hybrid search.

### E22. Capacity mode follows traffic shape · Measured and Vendor

- **Serverless** suits intermittent traffic and costs nothing idle. Its ceiling cannot be raised, it carries an SLO rather than an SLA, and it runs in a single region.
- **Provisioned autoscale** suits sustained traffic that needs predictable performance.
- An account converts from serverless to provisioned one way only.
- Serverless measurements are floors, not guarantees.

Source: [Choose between provisioned throughput and serverless](https://learn.microsoft.com/en-us/azure/cosmos-db/throughput-serverless).

### E23. Keep no mutable copy of permissions · Design principle

The index stores no permissions, and the system of record is checked live. A stale index can then cause a miss, but never a disclosure.

This project applies the principle to agent–library attachments. The platform owns them, and the index holds only the immutable personal-library binding, which cannot go stale.

### E24. ~~There is no exact reference for a hybrid search~~ · Withdrawn (see E27)

*Withdrawn in Phase 1.* The observation below is real, but its explanation was wrong: the hybrid searches compared here were not ranked at all (E27), so the brute-force flag had nothing to change. Whether `VectorDistance(…, true, …)` inside a correctly routed `RRF` forces brute force is untested.

Forcing brute force with `VectorDistance(…, true, …)` inside `ORDER BY RANK RRF(…)` changed nothing observable. All 20 such searches cost exactly what their normal versions cost, retrieved the same documents and returned the same results. Outside `RRF` the same flag raised a vector search from 15 RU to 114 RU and read every chunk.

So recall "against exact search" is meaningful for vector-only searches only. The canary records hybrid agreement with the brute-force variant but does not assert it. Hybrid ranking quality has to come from an evaluation set with known answers (N3; `build-plan.md` Phase 5).

### E27. A hybrid query routed by partition key does not rank · Measured (Phase 1)

The Phase 1 exit run searched one 5,535-chunk library of 20 mixed documents through the API, with `partition_key=[libraryId]` as for vector search. All 11 searches, on unrelated questions, returned the same ten chunks (the first ones written) at exactly 3.91 RU in one HTTP response: the Phase 0 pattern (E21).

A diagnostic ran four of the questions five ways against the same library:

| Query | Partition key | Ranks? | RU | HTTP responses |
|---|---|---|---|---|
| `ORDER BY RANK RRF(VectorDistance, FullTextScore)` | `[libraryId]` | No: same ten items for every question | 3.91 | 1 |
| the same | none (library in `WHERE` only) | Yes: the right document first for all four | 128–191 | 4 |
| `ORDER BY VectorDistance` | `[libraryId]` | Yes: the right document first for all four | 8–16 | 1 |
| `ORDER BY RANK FullTextScore` | `[libraryId]` | No | 3.91 | 1 |
| the same | none | Yes, but poorly (below) | 39–71 | 3 |

The cause, by inference from the response counts: given a partition key, the Python SDK (`azure-cosmos` 4.17) sends the query straight to the partition without fetching a query plan. `ORDER BY RANK` needs the SDK's client-side pipeline (query plan, global full-text statistics, component queries, fusion). Without it, Cosmos returns `TOP` items in storage order, with no error.

Consequences:

- Search defaults to vector-only (`SEARCH_MODE=vector`). Hybrid is a setting, and its queries are never routed by partition key (`src/fli/query.py` `partition_key_for`).
- Routed correctly, hybrid costs 10–15 times a vector search, in four round trips. Its full-text statistics are computed over the whole container rather than the library, so its cost may grow with the number of libraries, against E3's premise. Phase 4 measures it.
- Full-text ranking on its own put the same long chunks first for unrelated questions, because the lexical terms include common words ("who", "is", "how"). Hybrid still found the right documents through its vector side. A stop list belongs before any hybrid evaluation.
- The canary now fails when different questions get the same hybrid results (`hybrid_ranks`).
- Vector measurements (E8, E12, E25) are unaffected: vector search is correct when routed by partition key.
- The SDK floor is the measured version, `azure-cosmos` 4.17.1. Whether a partition key skips the query plan may differ between versions; the canary's `hybrid_ranks` check catches a change on live runs.

*Investigated 2026-10-28 (E56).* The inferred cause is now observed in the SDK's requests and matches a Microsoft maintainer's explanation of the same behaviour in the .NET SDK. It is a client-side gap, not a misuse here; the routing rule stands.


### E25. The vector index engages minutes after writes · Measured (Phase 0) and Vendor

Microsoft documents that vector indexing is asynchronous. On a new container, after loading 1,500 chunks in 56 seconds:

- every vector search scanned all 1,500 chunks at about 114 RU for 5½ minutes;
- the same search without the partition-key prefix started using the index at 339 seconds, and with the prefix one poll later, at 369 seconds;
- from then on, searches cost about 15 RU.

Two consequences:

- **Results stay correct while the index catches up.** Search just costs what a scan of that library costs. For a small library that is cheap; a 1,500-chunk scan is 114 RU.
- **Any measurement of search cost must first wait for the index.** The canary polls until a search stops scanning, and records how long it took. A first canary run that searched after 30 seconds failed for exactly this reason.

The partition-key prefix (`partition_key=[libraryId]` on a hierarchical key) made no difference to whether or when the index engaged. Only a new container was measured. How long a new library in an already-populated container takes is unmeasured (N12).

### E26. Search visibility follows `activeGeneration`, not `status` · Inference (design consistency)

Spec 0.3 had search return only documents whose `status` was `ready`, and set `status: processing` at the start of every reprocess. A replaced document therefore vanished from search while its new version was processed, contradicting the rule that the old generation stays searchable until the new one commits (`spec.md` §7.8). A failed replacement would have hidden the document until someone re-uploaded it.

The fix: visibility depends only on `activeGeneration` (and `deleting`). `activeGeneration` is `null` until the first generation commits, so half-written chunks of a first upload are never visible either. Not measured; it follows from the spec's own rules. The unit tests in `tests/test_ids_and_generation.py` encode it.

The purge follows the same rule. Spec 0.4 purged generations below the committed one, which missed chunks written by a generation that was abandoned or failed after the last commit. `purgeDocument` now deletes every generation that is neither active nor pending, which is safe because messages for one library are processed one at a time (§7.1). Since Phase 3 it also spares any generation above the newest one its read shows, which a stale read may miss (E28, E30).

### E28. Deletion must be retryable, and the worker must not trust its first read · Vendor and inference

Microsoft documents that under Session consistency a client that has not written to a physical partition reads it with Eventual consistency, from a single replica that may lag. The API and the worker hold separate Cosmos clients, so a worker reading a record the API has just marked `deleting` may get the earlier version.

Before the independent review (`review-response.md`), two paths left a deletion stuck:

- **A stale read in the worker.** `purgeLibrary` logged "ignored" and completed. `purgeDocument` took the generation-tidying path, which deletes nothing of the active generation.
- **A failed queue send in the API.** The record was already `deleting`, and the request failed with an unhandled error.

Either way the record stayed hidden as `deleting` for good, its chunks and blobs were never removed, and a second `DELETE` returned `404`, so nothing could retry it.

The fix (`spec.md` §5 rule 5, §7.1):

- A repeated `DELETE` queues the purge again, and a failed send returns `503 queue_unavailable`.
- A purge queued by a deletion carries `deleted: true`. If the worker does not yet see `deleting`, it raises, and the message is redelivered after a one-second pause.
- A purge that fails on its last delivery is logged; Phase 5 alerts on it.

Not observed live: it follows from the documented semantics, and `tests/test_worker_handlers.py` and the API tests encode it. Within one API process, a search reads with the same client that wrote `deleting`, so it sees the deletion. Across API instances (Phase 5) that is not proven (N13).

**Replacement (Phase 3)** meets the same semantics twice:

- **Ingest.** `PUT …/content` writes the new `generation` and `pendingGeneration` through the API's client, then queues `ingest`. A worker that reads the earlier version would see the generation as not pending and complete the message: the replacement would be lost, stuck as `queued`. The message names its generation, and generations only increase, so a record whose `generation` is lower than the message's is provably stale. The worker raises and the message is redelivered, as for `deleted: true`.
- **Purge.** The API stores a replacement's original before any worker read can show its generation. A purge that deleted "every original except active and pending" on a stale read would delete it. A lagging read can only under-report the newest generation, never over-report it, so the purge deletes only generations at or below the `generation` it reads, never above (E30).

A stale read that persists through all five deliveries dead-letters the ingest, and the replacement stays `queued` until the `PUT` is repeated. That is the same gap as a dead-lettered purge; Phase 5 alerts on both.

**Metadata (Phase 3).** `PATCH` writes a document's author, period and tags through the API's client, then queues `retag`. A worker that read the earlier record would copy the old metadata onto the chunks and complete, and filters would keep matching the old values until the next `PATCH`. Each `PATCH` raises the record's `metadataVersion`, and the message carries it. A record whose `metadataVersion` is lower than the message's is provably stale: the worker raises and the message is redelivered. One that is higher means a later `PATCH` has queued its own `retag`, which copies everything, so this one completes without work. Not observed live; `tests/test_worker_handlers.py` encodes it.

Source: [Consistency level choices](https://learn.microsoft.com/en-us/azure/cosmos-db/consistency-levels) (updated 2026-04-27).

### E29. Bound what one document can cost · Measured (locally) and inference

The upload limit bounds bytes, not work. How many chunks a file makes depends on how dense its text is: a 100 MB PDF that is mostly images makes a few hundred, a 100 MB CSV about 50,000.

**Measured** with the `cl100k_base` tokenizer, no Azure involved. Under `chunking-v1.0`, the heading was carried whole into every chunk and subtracted from the 500-token budget. An 1,800-token section made:

| Heading | v1.0 chunks | v1.1 chunks |
|---|---|---|
| none | 5 | 5 |
| 300 tokens | 14 | 6 |
| 450 tokens | 75 | 7 |
| 520 tokens | 1,650 | 7 |
| 5,000 tokens | (one per body token) | 17, none over 500 tokens |

At 520 tokens that is about 861,000 tokens embedded and about 238,000 RU of writes at E10's 144 RU per chunk, for 1,800 tokens of text. A DOCX paragraph styled as a heading is enough. `chunking-v1.1` carries at most 64 tokens of heading and puts the full heading at the start of the body. Headings of 64 tokens or fewer chunk exactly as before.

**Inference**, from the settings and E10:

- A 50,000-chunk document (about 20 million tokens) embeds for about 2¾ hours at the default 150,000 tokens per minute. The worker renews a session lock for at most an hour, so the message would be redelivered mid-flight and redone, up to five times.
- Its writes queue ahead of every other library's on the worker-wide write cap, and its embeddings share the deployment's quota with search. That breaks `spec.md` §7.1's promise that one library cannot starve the others.
- Its vectors take about 5 GB as Python floats in one worker.

Hence `INGEST_MAX_CHUNKS_PER_DOCUMENT`, default 5,000: about 2 million tokens, embedded in about 13 minutes. It is checked after chunking and before embedding, so refusing a document costs nothing. It is a setting, so raising it is a configuration change. The proper fix is to embed and write in bounded batches (`build-plan.md` Phase 5), which removes the starvation and memory limits, though not the lock limit.

### E30. Replacement: one original per generation, no generation reused, underfill reported · Inference (design consistency), with unit tests; underfill measured (Phase 3)

Three problems surfaced when document replacement was built (`review-response.md` findings 6 and 7, and one found in planning). Each follows from the rules already here, and `tests/test_documents_api.py`, `tests/test_worker_handlers.py` and `tests/test_search_api.py` encode them. The Phase 3 live check then observed the underfill (below). The other two were not observed live.

**An original per generation.** Originals were stored at `{libraryId}/{documentId}/original/{fileName}`, and blob versioning is off. A replacement with the same file name overwrote the original of the generation search was still returning. Had the replacement then failed, the active generation's original would have been gone, and with it the ability to rebuild that generation (E16). Each generation now has its own path, `…/original/{generation}/{fileName}`, chosen over blob versioning because it needs no infrastructure change and the record need not track version ids. Only the active generation's original is needed for a rebuild, so the purge deletes the others; blob soft delete keeps them for 7 days.

**A generation number is never reused.** Without a counter, the next generation would be `max(activeGeneration, pendingGeneration) + 1`. After a failed generation 2 that reads as 2 again. If the purge after that failure never ran, chunks such as `{documentId}:2:50…99` from the failed file survive, and when the new generation 2 commits with fewer chunks they become visible: content from a file that was never accepted. Deterministic chunk ids make this possible; a counter prevents it. The record's `generation` only increases. It is also what makes stale reads detectable (E28).

**Underfill is reported, not refetched.** The generation check (`spec.md` §8 step 6) drops chunks after Cosmos has chosen the top `2 × top`. Replacement makes this routine: the new generation's chunks are in the index, invisible, for the whole write, and they are near copies of the active ones, so they compete for the same slots. Then the old generation's chunks do the same until the purge runs. Two remedies were weighed:

- **Fetch again** at the maximum window (40) when the first window was full and fell short. About 10–16 RU more for a vector search and about 150 RU for hybrid, only when triggered, and no help when `top` is 20, since the window is already 40.
- **Report:** say how many passages were left out, and that searching again later may return more.

Search reports. It costs nothing, it is never wrong, and the shortfall lasts only while a document is written or awaits its purge. An agent told that results were withheld can search again, or treat a thin or empty result as provisional (§9.2). Whether a refetch earns its cost can be settled with Phase 5's evaluation set.

*Phase 3 live check* (`records/phase3-exit-lifecycle-20261023T210242Z.json`): a 30-page paper was replaced by a different 18-page paper under the same file name, and the replacement committed 9 seconds after the `PUT`. Of the 4 searches made while it was written, one, 6 seconds in, came back with **no results** and the note. It asked the question the new paper answers. The new generation's chunks, written but not yet visible, filled the whole 16-chunk fetch window (`top` 8). Four seconds earlier, before those chunks were written, the same question had returned 8 results from the old generation. After the commit, all 68 searches returned 8 results of the new generation. So underfill can reach empty, not only thin. It is total exactly when the new version matches the question better than the old one, which is when an agent most needs the note.

### E31. Proposals fill gaps, never overwrite, and never fail a document · Inference (design consistency), with unit tests

A proposal is a model's guess, and `spec.md` §9.1 keeps accepted values distinguishable from a person's. Auto-accept therefore only fills what is empty. Replacing a value someone set would silently undo a person's decision. Such a conflict stays a proposal for review instead.

The proposal call is an enhancement on the ingestion path. Failing the document on a chat outage or a malformed answer would make search depend on the chat deployment. So a failure is logged and the document proceeds without proposals.

Accepted proposals are merged before the chunks are written, so auto-accept costs no `retag` (E10: a patch may cost close to a write, §7.7).

`acceptProposals` is checked against the record the API reads. Under E28 that read may briefly miss proposals the worker has just written, and the request is then refused with `400`; repeating it succeeds.

`tests/test_proposals.py` and `tests/test_proposals_flow.py` encode these rules. Observed live in Phase 3 (E32): with auto-accept, 12 decks had their tags at `ready` and no `retag` ran; every author already read from a file was kept; a replacement's new proposals waited rather than replace accepted values. None of 89 proposal calls failed, so the failure path is still observed only in tests.

### E32. Retag costs about 80 RU per chunk; proposals are accurate but their vocabulary drifts · Measured (Phase 3)

From the Phase 3 exit checks on 2026-10-23 (`build-plan.md` Phase 3), on the serverless demo account.

**Retag cost.** Accepting proposals on 30 documents patched 1,415 chunks for 112,649 RU: **about 80 RU per chunk**, from 73 RU for a one-chunk document to 80 RU per chunk for a 239-chunk one. That is a little over half a write (144 RU, E10), so Cosmos does re-index most of the item, as §7.7 feared. A 239-chunk document patched in about 8 seconds. The filters check timed a tag change reaching a filtered search in 5.8 seconds. Retagging stays cheap for single edits and expensive for bulk ones: re-tagging a 100,000-chunk library would cost about 8 million RU, about $2 on serverless. Accepting at ingestion (auto-accept) costs nothing extra.

**Proposal accuracy.** Authors proposed for 36 text, Markdown and HTML files that carry no author metadata matched the sample corpus's answer key for 34. The other two were defensible: the writer of a transcribed 1917 letter rather than its transcriber, and an author without the editor. Periods were proposed for 12 of the 36, each one consistent with the content (a dated shift handover, a month of sightings, the poems' 1998–2022 span); none was invented for an undated document. With `gpt-5-mini`, a call took 4–16 seconds and used 370–3,200 prompt and 560–1,900 completion tokens. Office, PDF and email files carried their authors in metadata, so their author proposals were never needed.

**Vocabulary drift.** Told to reuse the library's keys and values, the model often did not. One library ended with `document type`, `doc_type`, `doc-type` and later `documentType`; `company=PDF Solutions` beside `company=PDF Solutions, Inc.`; and one-off trivia tags such as `cake=lemon and elderflower`. A tag filter matches exactly, so drift splits documents across spellings and fills the tool definition's tag list (50 most used) with near duplicates.

So a prompt is not enough, and parsing now maps each proposal onto the library's own spellings (`spec.md` §9.1, `Spellings` in `src/fli/proposals.py`): `documentType` becomes `document type`, `PDF Solutions, Inc.` becomes `PDF Solutions`, and authors such as `A; B` and `A, B` meet. It merges only spellings of the same words. Synonyms and abbreviations (`doc_type` against `document type`) still depend on the model reusing the vocabulary it is shown, and the prompt now asks for keys in snake_case and for shared facets rather than trivia. Spellings already stored are not rewritten; an admin can merge them with `PATCH`. Replayed over the live library's accepted vocabulary, the mapping merges 85 keys into 80, 141 tag pairs into 137 and 20 authors into 19. Most of that library's drift is therefore synonyms, abbreviations and one-off tags, which only the prompt addresses.

*Live, 2026-10-23.* The new prompt and mapping tagged 12 DOCX files, with auto-accept, in a library whose 12 decks had been tagged under the old prompt (26 keys, all already snake_case). None of the 12 calls failed. The DOCX files got 44 tags (3.7 per document, against 4.8 for the decks) on 13 keys, 7 of them already in the library. `document_type` was on all 12 and `topic` on 11. Every key was snake_case, and 8 keys were used by one document only, against 20 of 26 for the decks. No trivia like the earlier `cake=` tag appeared. Some tags were still too specific to filter on (`baked_good=croissant`, `technique=lamination`, a `hazards` value listing three hazards), and the pull toward reuse can overreach: a small-claims court guide was tagged `topic=grievance`, a value taken from the grievance procedure. One batch against another of a different file type is a direction, not a controlled comparison; the Phase 5 evaluation set should settle it.

### E33. An unparseable file is `encrypted` only when it shows protection · Measured (Phase 3)

The extractor inherited a rule that any file it could not parse, for a reason it did not recognise, counted as `encrypted`. That was meant to exclude rights-protected content safely. Live on 2026-10-23, a damaged `.docx` (a zip header followed by text) and a plain-text file named `.pdf` both failed as `encrypted`. An admin reading that looks for a password or a rights policy that does not exist.

Encrypted Office files arrive in an OLE container and protected PDFs carry an `/Encrypt` dictionary, so protection can be seen. The fallback is now `parser_error`, and `encrypted` needs that evidence: an OLE container under a modern Office extension, with no marker recognised, still counts as encrypted, since nothing else should arrive that way. `tests/test_extraction_and_chunking.py` encodes it. Either way the file fails and nothing of it is searchable, so the change affects only what the admin is told.

### E34. Whole-file tasks need a complete retrieval path alongside passage search · Design, locally tested

On 2026-10-26 the user described platform-developer feedback: an answer about a complete document can need evidence beyond a RAG top-k window. The requested policy puts the scope decision with the agent, prioritizes answer quality, and accounts for input cost, latency and attention. The user also explicitly requires both directions within one question: reading full files then searching other files for supporting passages, or discovering passages then escalating to one or more full files, without routine confirmation.

The implementation adds document discovery, complete text reads and a transport-neutral tool bundle. It keeps full extracted sections before chunk overlap, checks active generations and content integrity, distinguishes legacy indexed text, exposes token estimates and all-or-nothing budgets, and keeps personal-library binding checks. Cosmos remains the searchable store; Blob additionally holds derived extraction artifacts handed to the model. This changes the earlier search-only tool/agent and storage descriptions in the specification. The documents definition gains the missing authored-date index; vector settings are unchanged.

`tests/test_reading.py` validates the deterministic service and scripted-agent paths, including both retrieval directions, mixed evidence, metadata pagination, lifecycle and refusal cases. It does **not** measure real-model scope selection, latency, Azure query behavior or answer-quality improvement. Those remain a live exit check in the build plan. Details: [document-retrieval.md](document-retrieval.md).

### E35. Adaptive retrieval smoke-tested live; quota and passage budgets affect the demo · Measured

On 2026-10-26, a dedicated test library ingested four real research PDFs (73 pages) with pre-chunking extraction artifacts. Catalogue paging, inspection, complete batch reads and budget refusal passed. A complete four-file response was estimated at 74,661 tokens, at 11.22 RU and about 0.90 seconds server time. The model then completed full-files → supporting passages and passages → complete file → supporting passages, with the intended complete-file selections verified. The passing metrics-only record is `records/document-retrieval-20261026T165258Z.json`.

The initial model run hit the prototype's token-rate allowance. A pre-fix run also withheld passage results near the remaining context limit, leading to extra model calls. The demo now fits a smaller, explicitly labelled set of passages into the remaining budget; complete-document reads remain all-or-nothing. Provider-directed retries and a bounded completion allowance handle transient rate limits. A smaller real paper made the multi-file model scenario fit the existing allocation. No quota increase was needed.

The final explicit-sequence smoke scenarios took about 81 and 68 seconds including rate waits, across six and four model calls. Input token usage is cumulative across those calls, not a single-file size. These results establish that the operations compose live; they do not establish uncoached routing accuracy or answer/citation quality. The record explicitly marks answer quality unassessed. Human testing and the broader evaluation remain required. Runtime environment identifiers are excluded from repository evidence.

### E36. Prototype performance views distinguish retrieval from model time · Measured

The library workbench's six-page smoke check captured 18 chunks, 6,584 actual embedding input tokens over two requests and 2,592.65 RU for chunk upserts (`records/library-performance-smoke.json`). The worker records these with the active generation; older documents remain unmeasured. Retrieval history is an optional external single-host journal with bounded scans, not production analytics or lifetime billing.

A manual mixed-file question followed catalogue → complete-file read → supporting passage search. Its client-side retrieval time was about 1.98 seconds and reported retrieval RU was 34.30; total response time was about 37.75 seconds. Four model requests occupied about 35.60 seconds, including about 25.74 seconds for the final answer, with no recorded rate-limit waits. Actual token usage was 50,128 input and 3,010 completion tokens cumulatively. These numbers separate the prototype model/orchestration behavior from the retrieval architecture; they are not scale benchmarks.

The answer's tool sequence worked but its source interpretation needed a correction: long-context positional bias does not establish that loading a whole original file cures missing evidence. The agent guidance now separates complete-coverage/global-synthesis needs from attention costs, and proposed routing policies from cited findings or specialized trained critics. Retrieval correctness, performance and presentation remain the priority; answer-quality evaluation is a separate gate. Details and exclusions: [observability.md](observability.md).

### E37. Mixed evidence reduced final context, but not cumulative cost in a manual pair · Measured

Two fresh chats with the same library and agent instructions compared a broad request (two complete files) with explicit per-source scope (one complete primary file plus eight reference passages). The mixed sequence worked without user consultation between operations. Final-answer input fell from 17,670 to 11,078 tokens, a 37.3% reduction. Cumulative model input increased from 25,161 to 26,223 tokens; reported retrieval RU increased from 17.61 to 29.01 and retrieval time from 0.96 to 2.05 seconds. End-to-end time was about 52 seconds for both. No rate-limit waits were recorded.

This demonstrates selective context and live tool composition, not a general RAG cost/latency advantage or measured improvement in model attention. Different wording, output lengths, cache behavior and an additional model call confound this single pair. Independent answer-quality assessment remains open. The consuming agent/builder owns scope judgment; the retrieval service owns clear affordances, provenance, completeness and costs. Metrics and limitations: `records/full-vs-mixed-retrieval-20261026.json` and [observability.md](observability.md#whole-files-versus-mixed-evidence).

### E38. Image meanings, visual return and vector-chart PDFs (2026-10-26) · Measured

The user requested that image meaning be searchable like passage text and that agents be able to find a vaguely remembered chart, read its explanation and reproduce it inline. They explicitly expanded Phase 3B to PDF vector charts. Implementation and consuming-platform contract are in `image-retrieval.md`.

`records/phase3b-images-20261026.json` is a live smoke check using four invented fixtures: a GDP chart drawn with PDF path commands, regional-margin pictures in DOCX/PPTX, and a standalone rainfall chart. All four ingested with an image chunk and measured vision usage. A vague GDP request retrieved the PDF visual page. Read-only, HTTPS, blob-scoped user-delegation SAS URLs were fetched successfully. A complete-document read returned the image and its source explanation. A regional-margin search found the deck. Actual model runs for both questions supplied native image content and returned inline image references with source discussion; the Streamlit UI displayed the GDP chart inline. An isolated live personal-library check also passed image replacement/deletion and binding/cross-library refusals. All 510 local tests, lint, formatting and the private reference-privacy check passed. Runtime IDs, source descriptions, answers and signed URLs remain outside the repository.

The check demonstrates the mechanism on this small corpus. It does not establish broad semantic recall, numerical transcription accuracy, general answer quality, DiskANN performance at scale, or whole-corpus visual completeness. PDF page rendering deliberately preserves vector drawings and context rather than claiming precise figure crops. Decorative paths can select a page, size rules can skip compressed pictures, and the visual cap can omit later candidates. Existing files require reprocessing. Visual token accounting belongs to the consuming platform; serialized full-read estimates cover text/links only. Generation-specific storage and lifecycle checks preserve the existing publication/purge rules; already issued links remain capabilities until their short expiry.


### E39. Immutable publication and retry checkpoints for visual generations · Measured and inference

The Phase 3B architecture review reproduced five local failures: a late overlapping attempt replaced the published extraction/chunks; downstream failure repeated successful vision work; the 10 KB default dropped a readable 640×400 chart (4,392 bytes); PDF page borders consumed a visual cap before a chart; and an empty configured OCR result blocked a usable vector-only PDF. The historical reproductions are in `records/phase3b-architecture-review-20261026.json`.

New worker generations conditionally create one canonical plan in Blob before embedding. Every attempt consumes that plan. Chunk writes with `contentHash` use Cosmos create-only operations and verify the existing fingerprint on conflict, preserving later metadata patches. The text artifact is create-only and checked on conflict; image paths include normalized-pixel hashes. This closes the reproduced overwrite race without changing partition or vector policies. Legacy/import rows retain upsert behavior; incompatible older partial generations must be reprocessed with a new generation. Metadata retagging remains an explicit mutable operation.

Successful descriptions receive generation-local, write-once checkpoints keyed by pixels, context/location/name, prompt version and model configuration. A saved plan bypasses extraction, vision and proposals on redelivery. Vision transport uses shared worker concurrency/cooldown. Concurrent cache misses can still call vision twice, and embeddings can repeat after failure; this is not a global exactly-once billing guarantee. Checkpoints follow the existing generation purge/soft-delete policy. No image bytes or cached descriptions enter Cosmos beyond the existing searchable representation.

`records/phase3b-hardening-conditional-20261026.json` uses real Cosmos and Blob operations and real text embeddings with controlled vision replies for fault injection. An overlapping late attempt left the published artifact/chunks and retagged author unchanged, and a full read succeeded. A simulated embedding failure then resumed from the saved plan with zero new vision calls. Blob create-only semantics were also verified, and the isolated library was purged. `records/phase3b-hardening-smoke-20261026.json` repeats all four formats and both real-model chart scenarios with actual vision calls. All 523 tests, lint/formatting and the reference-privacy check pass.

The byte threshold is now disabled by default; the pixel threshold and cap remain. PDF selection excludes recognized rectangular page borders and isolated rules. Empty OCR text can fall through to visual evidence, while parser/protection errors and page bounds still refuse processing. Skipped-candidate counts appear in search coverage. These changes fix the controlled cases, not all visual classification: other decoration, repeated logos, native Office chart objects and dense-page resolution can still affect coverage. Source anchoring, selective visual previews and broad recall/scale evaluation remain open. Session consistency across API clients and aggregate capacity across worker processes retain their existing caveats.

## Not proven

These are the honest limits of the evidence. Phase 0 and Phase 4 of `build-plan.md` are designed to close the first ones.

- **N1. ~~This exact configuration has never been built.~~ Built and passing at small scale (Phase 0).** float16, spherical, `indexingSearchListSize` 300, a shard key and hybrid search deployed together, and their stored definitions match `cosmos/*.json`. The canary passed at 1,500 chunks in one library (E8, E12, E25). What remains open is behaviour at scale (N11).
- **N2. Library-only sharding and prefix routing now have bounded direct measurements.** E68 compared 1,000–5,000-vector library queries across split and unsplit indexes while holding the application filter and partition prefix fixed. E69 extended the retained pair to 10k/25k/50k/100k scopes at 429,773 vectors on one physical range: both arms reported DiskANN and all filtered repeat means met recall@10 ≥0.98. In both the initial and separately approved full late twenty-question windows, absolute sharding savings at 50k/100k were smaller than each window's 5k saving. RU values varied over time; the later 50k/100k savings were larger than the initial savings. One library per size, one retained build and one final large-library inventory do not establish a universal size effect, permanent cost stability, large-scope background-growth flatness or split-library routing correctness.
- **N3. Hybrid ranking quality was unmeasured in the original evidence** (E21).
  The later [E67 quality pilot](hybrid-quality-results-20261103.md) measures a bounded
  procurement/DOCX scope; broad quality and scale remain open. Until Phase 1 it had never actually run ranked (E27); the source project's one hybrid check recorded only row counts and RU, not whether results were ranked (E57).
- **N4. A library spanning physical ranges and global top-k merging remain untested.** R1 (E65) verified a two-range container, but its library occupied only one range. Prefix-vector calls stayed on that range in complete visible telemetry; all 60 hybrid calls visibly contacted both. This does not establish split-library ranking, many-range behavior or absence of additional SDK requests where telemetry is incomplete. A split-library reproduction must verify document placement and query winners in different ranges before claiming correct global merging or changing routing/layout.
- **N5. The configured design uses preview features** (status checked 2026-10-28, E58). **Sharded DiskANN** (`vectorIndexShardKey`, public preview since April 2025, no GA notice at that check) gives each library its own vector index. The direct E68 ablation found lower scoped-search RU with sharding, while both layouts stayed flat as unrelated libraries grew; E2 alone did not establish that library-layout dependency. **Filtered DiskANN** (public preview since May 2025 at that check) routes a filtered search to its shard. The **spherical quantizer** (public preview since May 2026) has a GA fallback, product quantization, at somewhat lower recall (E6). Removing only the shard key leaves spherical quantization unchanged, so E68 does not establish an entirely GA configuration. *Corrected 2026-10-28:* this entry previously named only spherical; E68 subsequently separates measured cost savings from flatness.
- **N6. Microsoft asks to be contacted, and the route is uncertain.** Microsoft's vector-search (updated 2026-09-29), sharded DiskANN (2026-04-27) and performance-tips (2026-05-08) pages, read 2026-10-28, all ask users of vector search on containers with hierarchical partition keys to email the Cosmos search team so the account can be configured. The source project reports that this address rejected an external message on 2 August 2026, as a group that does not accept external senders (E57); that is not verified here. *Not resolved.* The remaining route is an Azure support request, by inference; no Microsoft page names it for this purpose. Treat Microsoft's confirmation as a production prerequisite.
- **N7. Not workplace content.** Earlier measurements did not use workplace documents, spreadsheets, emails or image descriptions. E38 adds invented chart/image descriptions, but broad workplace-content validation remains open. The demo corpus (`build-plan.md`) should include all of them.
- **N8. ~~float16 write cost was not measured separately.~~ Measured in Phase 0:** about 144 RU per chunk, not the 91 measured on float32 builds (E10).
- **N9. Proposal quality is untested.** Nothing measures how good AI-proposed descriptions and tags are; the review-and-accept step exists for that reason.
- **N10. ~~float16 is not in Microsoft's documented data types.~~ Corrected 2026-10-28: float16 is generally available (E58).** Azure Updates announced float16 for vector indexes as generally available in November 2025, and the vector-search page (updated 2026-09-29) and `VectorDistance` reference (updated 2026-04-15) list it. This entry said that in October 2026 the vector-indexing documentation listed only `float32`, `int8` and `uint8`. No current page matches that, and the vector-search page listed float16 before this entry was written, so it was most likely out of date when written (Inference). The open float16 risk is operational, not support status: two accounts in the source project stopped serving float16 (E17), with no Microsoft explanation, and the subnormal null-score behaviour (E8) is undocumented. The fallback is still float32 in a new container (E16).
- **N11. Scoped DiskANN is observed; crossover and steady-state costs remain bounded.** E12/E59 and E68's 1,000–5,000-vector probes used QuantizedFlat; E68 observed DiskANN only for its unsplit global control. E69 observed DiskANN for every tested 10k/25k/50k/100k library in both layouts, including the library-sharded arm, with filtered repeat mean recall@10 ≥0.98. The first tested graph point was 10k, not an exact or universal crossover. The separately approved full late suite reproduced the smaller absolute saving at 50k/100k versus its own 5k control, while RU values and the 25k/100k threshold outcomes changed between windows. Modes persisted, but one additional epoch around thirteen hours after the last write does not certify permanent settling. Fixed inventory, nonnested scopes, one build and one physical range limit steady-state and causal claims about size; background-growth, split-library and concurrent-load graph behavior remain open.
- **N12. ~~Index lag for a new library in a populated container is unmeasured.~~ Measured 2026-10-29 (E59):** a 1,500-passage library added to a container of about 177,000 passages was served through its index at the first poll after writing. At a million chunks it is still unmeasured.
- **N13. Visibility across Cosmos clients is unproven.** The API and the worker hold separate Cosmos clients, and under Session consistency a client reads another's writes with Eventual consistency (E28). Within one API process, a search sees that process's own deletes. A delete handled by one API instance and a search on another, or a search after the API restarts, may briefly return the deleted document. A commit by the worker may be seen late, which is a miss, not a leak. Test it before running more than one API instance (`build-plan.md` Phase 5).
- **N14. ~~Proposal quality and cost are unmeasured.~~ Partly measured (E32).** Authors and periods were accurate on a 36-file sample, and the chat cost per document is recorded. The model did not reliably reuse the library's vocabulary. Whether descriptions steer agents well is still untested; the Phase 4 routing report and the Phase 5 evaluation set should show it.

- **N15. Adaptive retrieval routing is only smoke-tested live.** Local/scripted tests and two explicit-sequence live questions establish the tools and composition contracts, not that a real model always chooses the right files or full/passages mixture. Evaluate realistic whole-file, all-by-metadata, ambiguous and mixed-evidence questions in both directions, with actual token use, cost and latency. Include localized, whole-file, all-by-metadata, vague-reference and mixed routing tasks, plus vague, caption-only and topic-only figures. E53 now plans section/document summaries for discovery and previews; compare them against current discovery/context before changing ranking or embedding defaults, preserving topic-only image and ordinary text recall. Catalogue pages and multi-document reads are not transactional snapshots; N13 still applies.

- **N16. Filtered image recall at realistic scale is unmeasured.** Small figure smoke checks do not establish recall when image rows are only 2–5% of a large library or the index uses DiskANN. Phase 4 must compare image-filtered vector searches to exact references, reporting recall@k, RU, latency and observed index type. Keep default `filterPriority` until evidence justifies changing it.

### E40. PDF figures and source captions replace page images (2026-10-26) · Measured

Review of four larger user-supplied PDFs showed that PDF raster objects and vector paths are unsuitable figure classifiers. A scan is a page-sized raster; a text-only page can contain a vector header bar. The earlier visual-page path therefore spent the image cap on pages and decoration. The user asked for individual images/charts/maps, separate page text, and associated source captions.

PDF worker ingestion now uses Document Intelligence `prebuilt-layout` with `output=figures`. Body paragraphs and reconstructed table rows become ordinary text; figure crops come from the service's figure endpoint, including scanned illustrations and vector charts. Source captions remain in ordinary text and accompany the image as explicitly attributed context/metadata. No page rendering or primitive-based fallback is used. Existing ready `pdf_page` generations remain readable; reprocessing publishes a fresh generation atomically. Native DOCX/PPTX pictures also retain caption associations when their adjacent style/label and position support one.

Selected-page live probes covered all four source roles: 18 pages yielded 12 figures. The report probe's text-only pages did not become images; a page in the scanned-book probe yielded two separate illustrations. Three detected captions were retained in ordinary text and associated with their figures. Crops were visually inspected on the raster and vector samples. Runtime source bytes, captions, crop images and service operations remain outside the repository. The user's explicitly requested documentation header is included separately as a supplied illustration.

`records/phase3b-figures-20261026.json` records the probes and a fresh four-format live smoke check. In that check all four files ingested; vague semantic retrieval, cropped PDF return, read-only image fetches, complete-document text/images and both real-model inline answers passed. All 537 local tests passed, including exact page-coverage refusal, figure-cap/text separation, interrupted-batch reuse, source-caption preservation, service authentication boundaries and shared layout throttling. No Cosmos container, index or partition change was needed.

Layout requests select at most 20 pages by default and freeze completed batch text, caption metadata and copied figure bytes under the generation prefix, so later retries do not depend on the service's temporary results. A shared governor permits two active layout operations per worker process. The default layout page limit is 2,000, checked before calls. Layout is billed per analyzed page, separately from the image-description cap; current selected-page requests resubmit the original source bytes and can incur upload overhead on large files. A failed unfinished batch can repeat; successful batches and vision descriptions are reused.

These checks demonstrate the revised mechanism and selected real-document segmentation. They do not establish broad figure/caption accuracy, numeric transcription accuracy, semantic recall or large-scale Cosmos performance. Learned layout can still miss, merge or misassociate visuals; size rules and the 50-image cap can omit candidates. Full-source library replacement runs are tracked outside the repository and will be recorded separately when complete. The platform's visual-token budget, session-consistency caveats and per-process capacity limits still apply.


### E41. Publish complete text before deferred image enrichment (2026-10-26) · Measured

The user requested that expensive image descriptions stop blocking already usable text. Ingestion now freezes canonical preparation, publishes all extracted text and text embeddings as an immutable snapshot, and queues `enrichImages` behind uploads already queued for the same library. It keeps the existing containers, partitioning, vector settings and durable session queue. Image-only files have no earlier text stage.

The document's generation identifies the source; `contentRevision` distinguishes text-only and enriched snapshots. `publishedChunkCount` hides unfinished image chunk writes. Enrichment appends image chunks without rewriting/re-embedding published text and atomically switches the extraction descriptor to a different immutable Blob. Complete-text reads disclose `visualsComplete: false` while images are pending/failed and recheck content revision to avoid mixed snapshots. Image failure preserves searchable text; replacement/deletion/supersession and personal-library checks remain in force. Unpublished same-generation artifacts remain inaccessible until generation cleanup.

All 545 local tests passed. New regressions cover early text search/full reads, queued uploads publishing text before enrichment, image failure preserving text, enqueue failure/retry without repeated text embeddings, unpublished image visibility, enrichment during a complete read, replacement/deletion between phases and metadata edits/duplicate delivery. Live checks against two larger uploads confirmed text search and complete-text reads while 48 and 50 images respectively remained pending; the API disclosed the incomplete visual coverage. `records/text-first-ingestion-20261026.json` contains role labels, counts and usage only. A fresh four-format live run also completed deferred image publication, vague chart search, signed-image fetches and complete reads with images (`records/text-first-enriched-smoke-20261026.json`).

This is staged publication, not per-page streaming. PDF layout and crop preparation, text embeddings and metadata proposals still precede initial text publication. Images become visible together when enrichment finishes. Session order means a newly uploaded file can still wait behind an image job that has already started; separating worker workloads for strict text priority would be a further scheduling change. Per-process capacity and existing cross-client Session consistency limitations still apply.


### E42. Select answer images, recover captions, and read known PDF pages beyond the cap (2026-10-26) · Measured

Two user questions exposed distinct issues. Search returned its default eight ranked candidates, while the demo rendered all unselected image hits as a gallery. One correct diagram also carried an inherited section heading, which the answering model called its label. In the illustrated source, indexed images stopped at page 44 under the 50-image cap; the requested picture was on page 94. Its text was searchable, but its picture was absent from semantic retrieval. Whole-file reads then hit the configured context budget despite the question being localized to one page.

The answering adapter now distinguishes section context from source captions, omits inherited context absent from nearby page text, and uses filename/page citations instead of opaque extraction figure numbers. The demo displays only images explicitly selected in the answer. Other image candidates are diagnostic text rather than a gallery of implied matches. Native search previews are limited to the leading image candidate, preserving input capacity for targeted source inspection. Explicit render handles accompany visual previews; an initial model replay that still omitted the image was caught before completion.

`POST …/documents:images` / `get_images_library_<name>` reads 1–3 identified PDF pages, returning selected-page text and at most 10 cropped source figures. This bypasses the semantic-description cap for source reading while retaining that cap for indexing cost. It makes no extra vision/embedding calls or Cosmos chunk writes. Generation-scoped copied crops/page text are checkpointed; matching indexed crops retain their existing image IDs via the immutable plan. Personal binding, isolation and lifecycle rechecks apply, including cleanup after a purge races materialization.

Source captions are returned and displayed separately. When layout misses an association, a conservative geometric fallback considers only aligned, close text with an explicit figure label or source attribution, excluding headings, ordinary prose, other pages/columns and ambiguous ties. It marks the attachment `adjacent_inferred` and preserves the source text. The selected diagram's actual adjacent caption was recovered this way. Missing caption metadata is looked up only for already-selected images, at most three source pages per turn. Recovered captions can trigger one context-bounded answer revision so the answer and displayed metadata agree; that revision cannot introduce new image selections. Retrieval and model usage include the extra work.

All 573 local tests passed. The two original questions were replayed with the actual answering model: one selected the correct diagram, and one retrieved the requested later-page picture using the new tool; both returned exactly one selected image inline. The diagram's associated caption accompanied that selection. Live source crops and cache-stable IDs were verified, with source bytes, prompts, answers and signed links held outside the reference repository. Evidence: `records/visual-answer-selection-20261026.json`. This is a small real-question regression check, not broad caption accuracy or semantic recall proof. Existing ingested descriptions remain immutable; targeted page lookup supplies missing source figures/captions without a full re-ingest.


### E43. Pair and store captions during ingestion; retrieval is read-only (2026-10-27) · Measured

The user clarified that an image's caption belongs with that image at ingestion. The prototype's post-draft caption recovery and extra answer-generation pass were the wrong normal path. They are removed. Caption extraction/association now completes before image publication, and indexed image metadata and searchable image text carry the same source caption or an explicit `not_identified` status. Captions remain in ordinary text too. No caption-only lookup or caption-driven answer rewrite occurs during an answer.

An immutable generation-local source manifest stores qualifying image bytes/references and caption associations beyond the semantic-description cap. The AI-description limit remains 50; source storage has a separate configurable cap of 1,000, with size/format/count omissions recorded by PDF page. PDF preparation retains metadata-only handles and native picture preparation uploads one image at a time, avoiding a memory-sized list of PNGs. The manifest publishes with the text snapshot before slower semantic descriptions finish. Selected-page reads validate and load stored manifests/page text and mint image links; they do no original-PDF parsing, layout calls, model calls or storage writes. Legacy files require reprocessing instead of answer-time repair. No Cosmos container, index or vector-policy change was required.

The agent receives image/caption metadata in the same tool result and displays the caption by default. The demo supports an explicit caption-omit rendering option while retaining source provenance. Existing active generations were rebuilt from the exact original bytes, reusing matching description checkpoints; old generations remained readable until publication. Stored-source and indexed-image coverage are reported separately, and complete text reads disclose additional source images outside their indexed image sections.

All 577 local tests passed, including source pairs available before vision enrichment, semantic/source caps, manifest integrity, missing originals at retrieval, lifecycle/isolation, default/omitted caption display, and model answers without recovery or revision calls. The two live documents stored 138 and 48 source images, with 50 and 48 semantic image chunks respectively. The real-model diagram answer needed only search and returned its caption; the later-page illustration answer used search plus a stored-page read. Each selected one image, with no caption-revision call. Live validation and counts are recorded in `records/ingested-image-captions-20261027.json`; runtime identifiers, captions, source bytes and answers stay outside the repository. These are mechanism/regression checks, not a broad caption-detection or retrieval-recall evaluation. The earlier E42 timings and recovery workflow are historical and superseded by this path.


### E44. Final image-path efficiency and readiness review (2026-10-27) · Verified locally and smoke-tested live

A final source review retained the current Cosmos/Blob division, shared text/image vector space, library-scoped queries, immutable publication and stored-caption retrieval. It found that enrichment eagerly downloaded all retained images and attempted to create their already-persisted blobs again. Enrichment now loads one crop at a time, releases its bytes after description and reuses its reference. A regression test verifies ordered download/description and rejects duplicate crop uploads. PDF normalization and text-section assembly run off the async event loop. The unused PDFium dependency from whole-page rendering is removed. A real-model replay also selected a same-subject image from a different page than the matching text. Native previews now supply an image only when it leads the overall result ranking, avoiding promotion of a lower-ranked picture over a leading text hit. All candidate descriptions/links remain available; an added scripted check covers both ranking orders. The later-page replay then selected the correct source page. This is a regression observation, not proof of deterministic model routing.

Coverage now keeps legacy visual omissions from claiming `visualsComplete`, and distinguishes extra PDF figures available by page from unindexed Office pictures that current direct-read tools cannot expose. Agent/tool guidance explicitly supports relevant figures alongside ordinary explanations, reuses returned image/caption evidence and avoids unnecessary caption repetition in the demo. The README, specification, integration guide and build plan describe the final path, rollout and caps together.

All 581 local tests passed on Python 3.14. Lint, formatting, packaging, documentation links and the private reference-privacy check are part of the readiness record. Real-model smoke checks are reported separately from scripted tests; neither establishes broad caption/figure recall, ideal illustration choices or production-scale performance. The earlier Session-consistency and aggregate-capacity caveats remain. Review: `docs/consults/2026-10-27-image-readiness-review.md`. Evidence: `records/image-readiness-review-20261027.json`.

### E45. Compact evidence, interleaved reads and bounded retrieval/vision follow-ups (2026-10-27) · Verified locally and smoke-tested live

Issue #2 was reviewed against the original priorities: answer accuracy before response speed and cost, autonomous mixing of full files and passages, ingestion-time captions and early text publication. The demo now projects tool text separately from visual attachments, removing signed links, geometry and telemetry while retaining full-read section text, source provenance, captions, limitations and size hints. Native image inputs and selected-image rendering still use platform-held attachments. Raw REST responses and service budgets remain compatible; API estimates conservatively count their larger JSON. Per-document tokenization runs off the event loop. Context accounting uses the last provider-reported prompt usage plus estimated additions; new/unreported images retain a configurable 8,192-token fallback and the answer reserve.

New enriched snapshots interleave figures by PDF page, PPTX slide or DOCX paragraph. Text-only snapshots and published text chunk IDs/embeddings remain unchanged; existing frozen generations and legacy indexed reads keep their order. Search exposes parent-file token size/representation using document records already read for visibility checks. Optional `distinctDocuments: true` selects the best visible passage per file within 40 ranked candidates, with per-file window counts and explicit non-exhaustiveness. Ordinary passage search, library binding, generation/publication fencing and query routing remain intact.

Image enrichment now bounds loaded crops per document by `VISION_CONCURRENCY` and describes them concurrently under the existing worker-wide HTTP governor. Failure cancels siblings; output indexes remain in source order, successful checkpoints remain reusable, crops are not uploaded again, and partial image publication is still refused. This supersedes E44's strict serial loading while preserving a configured memory bound. It does not increase HTTP quota or establish aggregate worker capacity.

All 600 local tests passed on Python 3.14, including out-of-order completion, cancellation, bounds of one/two/three crops, intact text snapshots, projected tool evidence, provider-usage fallback/new-image accounting, document grouping and isolation. Ruff lint/format, diff checks and the private reference-privacy check passed. The four-format live corpus confirmed interleaving in PDF/DOCX/PPTX, standalone-image compatibility, grouped search with parent sizes and stored-page reads. Projected full-read JSON used 30.6–33.4% fewer text tokens on these small one-image fixtures; all section text was unchanged. These savings are response-text measurements, not total model-cost reductions.

Two real-model smoke questions returned valid selected image references with native image inputs and no signed links/geometry in tool text. The vague-figure question used one search, two model calls, 15.50 RU and about 14.2 seconds total (0.75 seconds retrieval). The whole-file/supporting-evidence question used discovery, search, a complete read and a stored-page read across four model calls, 38.95 RU and about 31.1 seconds (1.65 seconds retrieval). In the latter, the model requested the complete read and a redundant same-page image read together. This is an observed remaining orchestration inefficiency, not evidence that the storage design needs both operations. These runs demonstrate composition/presentation, not broad answer quality, recall, fewer rounds or a controlled latency improvement. No before/after ingestion benchmark establishes a speedup from concurrency.

Evidence: [metrics-only live record](../records/retrieval-followups-20261027.json). Decisions, deferrals and rollout: [review record](consults/2026-10-27-retrieval-followups.md). Summary-vector rows and shorter image embedding context remain gated on labelled recall evidence; the REST `view=agent` envelope remains a platform-contract decision. Phases 4/5 now name these gates, realistic image-filter recall and the expanded routing/figure evaluation set (N15/N16). No Cosmos container, partition, vector policy or embedding model changed.

### E46. Natural multi-turn testing exposed a document-grouping trap and evidence-selection gaps (2026-10-27) · Observed live; read-only diagnostics

A natural request for meeting-ready research evidence and useful figures exposed a practical integration gap in the new optional document-grouping mode. The agent issued eleven searches, each returning one best passage per document, while trying to collect evidence inside one already identified long report. A full-read attempt was refused by the configured context budget. The demo exhausted twelve tool rounds and made a forced final answer: thirteen model calls, 321.88 retrieval RU, 101,715 model input tokens and 105.96 seconds, including a 30-second provider quota wait and 9.82 seconds of retrieval. Repeated grouped searches are not evidence that only one relevant passage existed.

The grouping implementation followed its contract, but the tool presentation and consuming loop did not recover from an inappropriate mode. The compact view retains the grouping note and per-file window count but omits the explicit coverage mode flag, and the usual count-based `thin` disposition is ambiguous for an intentionally one-file selection. Treat this as a usability/integration issue to fix, not as a general Cosmos recall or storage failure. A read-only replay returned one result grouped and eight ungrouped; the verbose ungrouped query still favoured introductory material, so ungrouping alone is not a proven answer-quality fix. Focused topic searches retrieved later relevant material; a targeted memory/context passage was found in the index.

A separate service-level read verified stored text and image sections for relevant later pages. Its projected response was about 97,683 tokens (43,868 body-section tokens, 39,639 image-description tokens, plus metadata), beyond the demo's 48,000-token context budget before history/output reserves. Full-read refusal preserved the intended completeness contract. Document-ID-scoped passage retrieval and bounded section/page reading merit explicit API/platform review as a middle path between ranked snippets and all-or-nothing full files; existing selected-PDF-page image reads already return page text but are described for visual lookup. No container/vector-policy change is justified by this observation.

Two image follow-ups each retrieved eight candidates. The first mostly listed them and offered another step; only after a further user request did four selected figures render. This is a model-routing/presentation defect despite explicit existing guidance to show useful returned images. The selected figures existed, but several were only broadly related to the requested context/continuity thesis. The summary overstated what its retrieved citations established and did not supply verified quantitative support. Directly relevant context/memory material was present elsewhere in the report; it supports narrower claims rather than a universal quantified benefit from adding context. The existing demo also retains prior user/assistant text but drops tool evidence/native inputs across turns, requiring fresh evidence delivery on follow-up.

Across the three original turns: 349.53 retrieval RU, 133,023 model input tokens, 9,070 output tokens, 495 query-embedding tokens, seventeen model calls, 142.53 seconds summed response time and 11.86 seconds retrieval. Diagnostic requests were recorded separately. The model, source generations, app settings and index were not changed during review. The next integration work should make retrieval mode/progress clear, improve focused query formation and stagnation recovery, preserve caption/relevance distinctions, and act on requested visuals without routine permission loops. Broader ranking/recall evaluation remains necessary; these probes do not establish an ANN recall score or a generally superior library organization.

Metrics and content-free findings: [casual test record](../records/casual-retrieval-friction-20261027.json). Visible conversations, source content, images, query text and runtime identifiers remain outside the repository. This extends E45's validation: deterministic contracts passed, but natural tool use revealed an unresolved integration gap in the newly added grouping option.

### E47. Separate versus combined libraries compared in a human-run eight-question pair (2026-10-27) · Observed live

A human ran the same eight prompts against an agent with four single-document libraries and an agent with one library holding the same four files. Each suite used one consecutive conversation, the same agent instructions/model/context/image settings and identical original bytes; image descriptions were independently generated. Both suites rendered all seven requested image placements. Principal fixture facts matched, with caption-provenance and unnecessary full supporting-file reads still observed. Raw answers/images were captured privately before switching agents.

The separate run used 310,458 model input tokens, 13,505 output tokens, 149 query-embedding tokens and 135.78 retrieval RU; the combined run used 129,764 input, 12,928 output, 148 query-embedding tokens and 198.82 retrieval RU. Summed response time was 226.22 versus 150.31 seconds, including 60 seconds of quota waits in the separate run and none in the combined run. Retrieval itself took 8.99 versus 8.38 seconds. There were 26 versus 21 model calls and 18 versus 13 tool calls. The separate agent exposed sixteen library-bound tools, versus four; first-request input before retrieval was 8,701 versus 3,562 tokens.

These observations apply to this adapter and model behaviour. Fixed run order, caching/quota, different schemas/vocabulary, independently generated descriptions and retained conversation text prevent a pure storage-layout causal conclusion. The combined variant used fewer model tokens but more RU. No dollar-cost, broad recall or universal library-organization claim follows. The associated eight-copy ingestion snapshot records vision/embedding tokens and write RU separately; long elapsed completion for combined-library Office files includes deferred-session waiting, not merely vision execution.

Evidence: [paired metrics/ingestion record](../records/library-layout-manual-20261027.json); [test review and limits](consults/2026-10-27-agent-retrieval-test-review.md). This pair compares library configurations, not the implementation before and after issue #2.

### E48. Casual image references found the right source but exposed ambiguity and modality gaps (2026-10-27) · Observed live

Two casual references preceded E46's three-turn meeting-brief case. An informal diagram comparison found and displayed the correct figure using one search and two model calls (21.50 RU, 9,881 input/1,225 output model tokens, 26 query-embedding tokens, 14.64 seconds total/0.88 seconds retrieval). The comparison was correct under a plausible interpretation, but the intended referent remained ambiguous, the answer's opening could read like the opposite conclusion, and caption uncertainty was stronger in the renderer than in prose.

An ambiguous plot/water-marker question found the correct map and reported its markers/waiting-list facts correctly. It did not explicitly address a plausible plot-number interpretation. Two initial searches restricted results to text; discovery plus a complete guide read subsequently recovered the image. That path used four tools/five model calls (29.37 RU, 28,488 input/2,139 output model tokens, 50 query-embedding tokens, 29.31 seconds total/1.83 seconds retrieval). No provider quota wait occurred. The earlier diagram exchange remained in conversation history.

The source facts and image selection were checked against the original figure/map, not just generated descriptions. These are focused reviewer findings; they do not confirm the user's intended referent or establish broad semantic recall. They motivate explicit ambiguity handling, mixed/visual evidence access and clear separation of source captions, image text and interpretation. Evidence: [casual cases record](../records/casual-image-reference-20261027.json). Together with E46, these support the [proposed strategy](consults/2026-10-27-agent-retrieval-strategy.md), which is not implemented by this documentation change.

## E49: Agent capability corrections after natural tests (2026-10-27)

**Implemented after explicit user authorization.** [The contract](agent-retrieval.md) separates bounded semantic file selection from passage evidence, removes grouping from the agent search schema while retaining REST compatibility, adds document/generation/revision-scoped search and snapshot-bound evidence handles, provides all-or-nothing selected source reads plus paged outlines, and permits direct stored image-ID inspection across supported formats. Compatible existing artifacts require no re-ingestion; legacy precision/manifests are disclosed. The 50-image semantic cap was not the principal failure: relevant evidence was already available. No cap, vector/container policy, embedding input or quota was changed.

The adapter retains reference hints for revalidated follow-ups, signals repeated evidence extents, distinguishes UI attachment availability from actual native-input delivery, preserves caption/source provenance, and uses at most two repair calls for mechanically detectable answer omissions within the unchanged round/context bounds. It never displays every candidate automatically. These are capability/contract changes; prompts and deterministic checks cannot establish general relevance or resolve every ambiguous intent.

Local validation covers mode separation, SQL/routing invariants, scoped empty-result revision races, full/selected batch budgets, outline paging, stale/foreign handles, legacy overlap/precision, personal isolation, retained unindexed Office images without writes, repeated extents, reference-only session state, selected native inputs and bounded answer repair. Live read-only probes confirmed scoped queries and source expansion against existing Cosmos/Blob artifacts. Four iterative real-model replays used unchanged source snapshots and the same deployed model/48k budget. [Captures and assessment](testing/2026-10-27/agent-fixes/README.md); [metrics](../records/agent-capabilities-20261027.json).

Later replays delivered plural report images in the first meeting answer and recovered numerical source findings, avoiding the original eleven-grouped-search trap. The latest final follow-up stayed on the report after a reminder fix. The map's possible Plot 4 referent, inferred-caption qualification, causal overstatement and unsupported reuse/service claims remain model-quality findings. A shorter/cheaper answer is not accepted merely because tool checks pass. Single iterative paths do not prove general latency, RU/token savings or recall; repeated held-out evaluations remain required. No production source/answer logging was added.

Validation for this implementation: **611 tests passed**, Ruff lint/format and private reference-privacy checks passed. Original replay captures remain immutable; the new sanitized pack includes all four iterations and live probes, including remaining quality failures.

## E50: Keep the library and agent-development scopes separate (2026-10-27)

After E49, an uncommitted attempt to address ambiguous wording and research overstatement expanded into extra interpretation/semantic-review model calls and numeric-homophone handling. The user clarified that the ambiguous reference was a typo and explicitly challenged the scope expansion into agent development. The experiment was removed; [the boundary decision](consults/2026-10-27-library-agent-scope.md) and [sanitized diagnostic runs](../records/agent-scope-experiment-20261027.json) preserve why. Schema/quotation failures and degraded fallback answers are not accepted as quality gains.

The retained change is ordinary reference-adapter guidance to state what a cited study's intervention/comparator actually establish and keep broader context/memory hypotheses qualified. It adds no extra model call or sharing gate. Retrieval/provenance remain the library's responsibility; subject relevance, interpretation and scientific claim strength remain the consuming agent's. Existing E49 capabilities remain intact. Do not resurrect the removed experiment as implicitly approved work.

## E51: Browser rerun left the old demo adapter in memory (2026-10-27)

The first new-agent browser test failed with `TypeError` before retrieval, despite the API serving the current four-tool bundle. A temporary content-free diagnostic of the **live UI process** showed that its imported `run_turn` still lacked `evidence_ledger`, while the updated page supplied that keyword. Streamlit **Rerun** had refreshed the page without refreshing that imported function/cached process state. Fresh-process API/model replays had not exercised this deployment mismatch. The earlier claim that a browser rerun alone made Chat ready was incorrect.

Restarting only the Streamlit process reloads the adapter and cached clients; persistent agents, attachments, files and indexed generations are preserved. The temporary diagnostic was removed. This is a process-deployment correction, not a retrieval/storage or agent-policy change. Refresh API and UI processes together when their tool contracts change; do not infer live UI readiness from a separate Python test process.

After the UI process restart, the same user question completed in the browser with an answer and three source images: 5 retrieval calls, 67.21 RU, 65,363 cumulative input tokens and 3,158 output tokens; total response time 44.01 seconds. [Verification metrics](../records/ui-restart-verification-20261027.json) and [sanitized visible result](testing/2026-10-27/captures/ui-restart-success.txt). This proves the runtime mismatch is resolved, not broad answer accuracy or a performance gain.

## E52: Latest browser spots succeed on retrieval/display but retain integration inefficiencies (2026-10-27)

The refreshed Combined agent answered the casual Microsoft-report question and an explicit Plot 4 question. The report result found pages 26/27/36 and displayed three figures; the map result correctly answered that Plot 4 has no W marker and is not waiting-listed, identified waiting-list plots 5/8 and showed the guide map. Comparison used the committed source text and map. [Measurements and assessment](../records/latest-browser-spots-20261027.json).

The report answer still over-associates a figure: page 36's Promptions screenshot is explicitly an **ephemeral** UI example, while the answer uses it alongside a persistent-interface argument. Text on that page distinguishes ephemeral Promptions from persistent DynaVis/JELLY. Some across-session memory language is also an inference from narrower collaboration/interface evidence. These are consuming-agent source-association/interpretation findings, not proof of missing ingestion or index evidence.

Both answers used five retrieval calls and six model calls, without quota waits. Report: 44.01 s total, 3.39 s retrieval, 67.21 RU, 65,363 cumulative input / 3,158 output tokens. Map: 31.36 s total, 4.00 s retrieval, 61.01 RU, 51,382 input / 2,316 output. Four text-only searches preceded the map's small full read; the first three repeated the same three text locations, and a no-progress signal fired. Most wall time was model/network processing, with repeated prompt context contributing cost. Cached-input tokens are included in total input, not additional to it.

No native image pixels were supplied to the model in either turn. Returned images were displayed and their stored descriptions/context were available. These runs exercise ingestion-to-retrieval-to-display, including bounded source expansion, but not selected native visual inspection. A single pair of different questions is not a controlled recall/latency/cost benchmark and does not motivate expanding the library into a semantic sharing gate (E50).

## E53: User prioritized the next integration and retrieval roadmap (2026-10-27)

After reviewing the original issue #2 deferrals, the user requested [planned development](consults/2026-10-27-retrieval-roadmap.md) in this order: compact REST evidence/attachment responses for easy integration; section-aware image context with generated section summaries also useful for selecting/scoping text passages; and document summaries for both semantic file selection and human-readable interface previews. The user accepts extra ingestion model/embedding cost for meaningful section summaries and explicitly requires care not to lose information that helps vague image retrieval. A heading alone is not the desired section representation. These are planning decisions, not implementation or measured gains.

Microsoft's linked layout documentation supports section/subsection structure and figure-related elements, but current PDF code mainly chooses bounded same-page image context. The roadmap calls for preserving structural provenance, generating labeled section overviews from source content, and evaluating shared section-summary context and semantic section selection. It retains original evidence, uncertain-membership disclosures and broad-search fallback; summaries do not become a compulsory exclusion filter or substitute citations. Existing opening-text document descriptions remain discovery hints, not full-document summaries.

The prior requirement to demonstrate a file-selection failure before planning document-summary vectors is superseded by the additional interface-preview use case. Rollout still requires coverage/recall and cost comparisons, publication/lifecycle/backfill design and text-first availability. No runtime behavior, source data, embedding defaults, container policies or deployed processes changed in this documentation update. The library/agent scope boundary in E50 remains in force.

## E54: Compact REST evidence and attachments (2026-10-27)

**Roadmap item 1 implemented and locally validated.** The [supported contract](compact-rest.md) adds `?view=compact` to search, both discovery modes, full/selected/outline reads and stored-image inspection. `fli.compact.v1` separates model-facing `evidence`, platform-held `attachments` and operational `metadata`; default/explicit raw REST and existing error envelopes remain compatible. The demo consumes this envelope instead of maintaining a separate projection. A [small independent consumer](../examples/compact_rest.py) retrieves evidence, revalidates selected image IDs, displays source captions/provenance and optionally constructs native visual inputs.

Compact budgets count the complete evidence JSON with the named tokenizer, excluding attachment credentials, operational fields and native-image inputs. Required and returned counts are explicit. Full/selected batches remain all-or-nothing; refusal/inspection returns manifests, coverage and recovery instructions without source bodies, outline entries, candidates or attachments. Source text is never character-clipped. Compact reads bypass the raw stored-artifact size shortcut, which can include substantial omitted image metadata, and tokenize off the event loop. Raw read budgeting is unchanged. Original passage, neighbor, section, caption and page-context text remains intact. Generated image search wrappers can give way to explicit citations while descriptions remain intact; contextual headings and inferred captions stay qualified. Neighbor locations are unavailable in the existing raw response, so compact citations disclose that limit instead of borrowing the hit's page.

All existing library-path binding, personal isolation, source integrity, lifecycle and generation/revision checks precede presentation. No ingestion, embedding, worker, container/index policy, migration or re-upload is required. Section summaries and document-summary vectors remain later roadmap work. Already-issued image capabilities retain their existing expiry semantics and Session-consistency limitations are unchanged.

Validation: **641 local tests passed** on Python 3.14, including 30 compact-contract regressions covering raw compatibility, exact text/neighbor preservation, catalogue paging/unreadable files, semantic candidate limits, source-size hints, full/selected/outline budget boundaries, batch refusal, inspection, independent consumer display/native-input separation, demo adoption, caption qualifications, legacy overlap, stale/foreign references, integrity failures, authentication/personal binding, deleting libraries and post-link lifecycle races. Ruff lint/format, diff checks and the reference-privacy checker passed. No credentials, real signed links or private runtime identifiers are in the new artifacts. No new live Azure/model/browser run was performed; these checks establish the service/adapter mechanism, not general answer quality or production readiness.

The [response-text record](../records/compact-rest-responses-20261027.json) is reproducible with `python -m scripts.measure_compact_responses`, using invented PDF/Office fixtures, in-memory services and mocked layout/descriptions/embeddings. It compares canonical raw response JSON with compact evidence JSON using the real `cl100k_base` tokenizer, retaining all source text/descriptions/captions. Image-bearing responses use **17.8–33.7% fewer text tokens** in the committed run; discovery/outlines use **5.2–8.8% fewer**. Repeated runs vary slightly with generated IDs and timing. These are response-text differences, **not actual cumulative model-token, Cosmos RU, latency or dollar savings**. Presentation adds no Cosmos query and inherently removes no retrieval RU. Provider usage, repeated calls, native images and host serialization/context policy determine actual model cost.

Remaining integration choices are the host's model/tokenizer and native-image cost accounting, authorized image cache/proxy/expiry policy, display syntax and production authentication/deployment. Displaying attachments does not establish model pixel delivery; the service never claims native delivery. API/demo processes must refresh together, and a live consuming-platform evaluation remains necessary before claiming end-to-end savings or answer-quality improvements.

## E55: Isolated structured-retrieval experiment (2026-10-28)

The [lab](structure-lab.md) implements source heading trees, generated node
summaries with dependency reuse, source-subtree reads, inventory-based library
overviews, and matched shared/split Cosmos layouts. It preserves the existing
vector policy and library/document partition key in three new experimental
containers. The normal API and worker do not import the experimental module.

All three containers passed the standard canary with 1,500 real book passages
each and mean vector recall@10 of 0.985 against exact search. Index engagement
took 215–400 seconds. The initial structured corpus had 23 passages and 23
summaries across three synthetic documents; 72 vector/hybrid measurements across
both layouts completed without errors. A four-document snapshot added 84
measurements, including discovery of the new letter. These are functional
demonstrations, not evidence of general relevance gains or a preferred layout.
See the [sanitized record](../records/structure-lab-20261028.json).

Replaying the inventory required no summary or embedding calls. Adding a letter
required five summary calls and one embedding request while preserving all 23
existing document/section summaries and the owner's description. Removing it
reused the previously cached inventory. The selected salinity chapter returned
311 serialized evidence tokens versus 688 for the complete fixture; an inadequate
budget returned no source text. Those figures establish the mechanisms, not
general cost savings. Initial aborted summary attempts are excluded from the
per-invocation usage examples.

Local tests cover structure/source preservation, Unicode and heading boundaries,
complete subtree budgets, add/edit/delete dependencies, model revision changes,
bounded summary retries, cache reuse, typed query invariants, canary target and
cleanup isolation, receipt binding and identical A/B queries. Snapshot publication
is isolated and immutable; mutable-library concurrency, independent-client
freshness, production permissions and real agent answers remain integration work.

The user prioritizes reuse of Microsoft's existing tooling, including previews.
Document Indexer and Logic Apps KBaaS compatibility should be evaluated before
expanding custom ingestion. Their documented capabilities are external evidence;
this project has not deployed or benchmarked those services. The [proposal](consults/2026-10-28-document-understanding-proposal.md)
defines the reuse experiment and remaining acceptance criteria.

Validation at completion: **666 local tests passed**. Ruff lint/format, diff checks
and the private-deny-list reference-privacy check passed. Fourteen existing
TestClient timeout-deprecation warnings remain. No private environment identifiers
or generated source/summary text were added to the repository.

## E56: Hybrid search routed by partition key, investigated (2026-10-28)

E27 recorded that a hybrid query sent with the library as partition key returns unranked results, and inferred the cause from response counts. This entry tests that inference. Record: [`records/e27-hybrid-routing-20261028.json`](../records/e27-hybrid-routing-20261028.json). Read-only queries against one existing library on the demo account (1,008 chunks of 17 published research papers), four questions with different answers, `TOP 10`, the API's own rendered SQL. A shape "ranks" when the four questions return four different top-10 lists.

**The cause, observed · Measured.** `azure-cosmos` fetches a query plan only after the service rejects its first, direct attempt (`_execution_context/execution_dispatcher.py`). Request headers logged on 4.17.1 show:

- With the library as partition key, the SDK sends one query, scoped to the library's effective-partition-key range, and no query-plan request. The service answers it without an error, in storage order.
- Without a partition key, the direct attempt is refused, the SDK requests the query plan (advertising `HybridSearch`) and runs three component queries.

The SDK source on the repository's `main` branch was unchanged from 4.17.1 on 2026-10-28, and its changelog lists no fix.

**Microsoft's explanation · Vendor.** In [azure-cosmos-dotnet-v3#5332](https://github.com/Azure/azure-cosmos-dotnet-v3/issues/5332) (opened 2025-08-03, closed 2026-08-05), the same behaviour was reported for `ORDER BY RANK FullTextScore` with a partition key. A Microsoft maintainer replied that the query has to be rewritten from the query plan, and that the service cannot tell the right thing to do without it. Another maintainer linked a fix (PR #5273); the reporter found it resolved in .NET SDK 3.53.0. A commenter reported the same behaviour from Python and raw HTTP. Microsoft also states there that full-text querying is not supported through the REST API. Microsoft's [hybrid search](https://learn.microsoft.com/en-us/azure/cosmos-db/gen-ai/hybrid-search) (updated 2026-04-27) and [full-text search](https://learn.microsoft.com/en-us/azure/cosmos-db/gen-ai/full-text-search) (updated 2026-08-18) pages, read 2026-10-28, say nothing about partition keys.

**Call shapes · Measured.** RU per search, four questions:

| Shape | Python 4.17.1, 4.16.3, 4.14.0 | Python 4.9.0 | JavaScript `@azure/cosmos` 4.10.1 |
|---|---|---|---|
| Vector, library as partition key | Ranks; 12.7–13.0 RU, 1 response | Ranks | Prefix key rejected for every query |
| Hybrid, library as partition key | **No**: one list for all questions; 3.9–4.0 RU, 1 response | **No** | Prefix key rejected |
| Hybrid, full key (library and one document) | **No**; 3.85 RU | **No** | **No**; 3.85 RU |
| Hybrid, no partition key, library in `WHERE` | Ranks; 138–158 RU, 4 responses | Refused: code 2206, unsupported `ORDER BY` | Ranks; 117–130 RU |
| Full-text only, library as partition key | **No**; 3.9–4.0 RU | **No** | Prefix key rejected |
| Full-text only, no partition key | Ranks; 58–71 RU, 3 responses | Refused: code 2206 | Ranks; 38–45 RU |
| `full_text_score_scope="Local"`, with or without the library as partition key | Same rankings and RU as the default (4.16.3 and 4.17.1 only) | Not available | Prefix key rejected |

The query-plan request is not in these RU figures: `raw_response_hook` does not see it.

**Forcing the plan · Measured, test-only.** A test patch that makes the Python SDK request the plan before its first query (as .NET 3.53 is reported to) made every partition-keyed shape rank on 4.14.0 and later. With the library as partition key, its results and RU equalled the no-partition-key shape, and its component queries carried a partition-key-range id but not the library's key bounds: the routing was lost. With a full key, it ranked within that one document at 104–124 RU and kept the partition-key header. This is not a supported API and the service does not use it.

**What follows · Inference.**

- E27 describes a client-side gap in the Python and JavaScript SDKs. It is not a misuse of Cosmos here. The same behaviour appears in an independent SDK, on every Python version tested, and Microsoft has explained and fixed it in .NET.
- `partition_key_for` and `CLAUDE.md` invariant 2 stay as they are: no supported Python call ranks a hybrid query scoped by partition key. Re-test when a new `azure-cosmos` release names hybrid or full-text queries with partition keys; the canary's `hybrid_ranks` check catches a change.
- `full_text_score_scope="Local"`, which limits BM25 statistics to the query's partition-key values, is the documented remedy for E27's cost concern. From Python it cannot currently be combined with a working partition-keyed hybrid query, so its effect on cost and ranking is unmeasured here. Whether hybrid cost grows with the number of libraries remains a Phase 4 measurement.
- This single library sits on one physical partition, so these runs cannot show whether the no-partition-key shape fans out to other partitions on a large container (N4).

**The canary · Measured.** `scripts/canary.py`'s `hybrid_ranks` rule, applied to the live 4.17.1 lists, fails both partition-keyed shapes (one distinct list of four) and passes the working shape (four of four). The canary routes hybrid queries through `partition_key_for`, and `tests/test_canary.py` and `tests/test_canary_run.py` assert the failing case.

Not measured: hybrid ranking quality (N3), the .NET SDK, and containers with several physical partitions.

## E57: The source measurements re-checked against their own records (2026-10-28)

The source project behind E2–E20 returned a sanitized evidence pack, prepared in October 2026 from its committed records and per-search run files. It gave a verdict on each statement this repository made about its measurements. Each was checked against the entries here and applied as a dated correction in the entry itself: E2, E3, E4, E5, E6, E7, E8, E10, E11, E12, E14, E15, E17 and E20, plus "About the source measurements", N2, N3 and N6. The README, `brief.md`, `spec.md` §11, `capacity/` and `CLAUDE.md` invariants 2 and 9 were corrected to match. Earlier consult files are left as written.

The corrections that change what this project may claim:

- **The source queries never supplied a partition key.** Every "one owner" result was a cross-partition query with an owner filter on a single-partition container. Statements that the earlier measurements showed a search "reaching one partition" are withdrawn. The partition-key-routed path is measured only here: Phase 0's 15 RU and Phase 1's 8–16 RU vector searches, and E56's request trace, which shows a routed search sent to the library's partition range.
- **E2's 97–127 ms and 54–69 RU are decision scores, not observed percentiles,** from one build per layout, and the source records that its original analysis would have reversed the layout verdict. The direction (per-owner shards much cheaper) is supported by the E3 table and by E5. The size of the advantage in observed percentiles under real traffic is not established.
- **Missing the library filter is priced by the whole container** (E5): 7,812 RU at 112,000 vectors, 57,200 RU at a million. In one container shared by every library, that penalty grows with the whole organization's content.
- **The source corpus was synthetic in its owners, types and dates, and its "chunks" were whole abstracts** (E3).

**Where this project's view differs from the pack, or goes beyond it:**

- *Statement 15* asks that the measurements be cited everywhere with their conditions. They are now stated once, in "About the source measurements", and in each corrected entry where they change the meaning, rather than repeated beside every figure.
- *The pack's verdict on E3* calls "one graph" right. That holds for the source's shard-named searches; whether it holds for a partition-key-routed query on a sharded index is not directly observed here either. Cosmos's index-utilization report named the `/libraryId`-sharded index in Phase 0 (E12), which is consistent with it.
- *The pack's own reversal claim* (E2) and the per-slice table (E3) were computed by the source project for the pack and are not reproducible from this repository. They are recorded as reported.

**Nothing in the pack identifies an environment.** It names no account, subscription, tenant, endpoint or machine. It does cite a public GitHub issue that shows the author's account handle (E14's vendor confirmation); that issue is not linked here.

## E58: Microsoft's support status for this configuration, re-checked (2026-10-28) · Vendor

Read on 2026-10-28. "Updated" is the page's own last-updated date. Azure Updates entries were read through the Azure Updates API, because the web page renders client-side.

| Feature | Status | Source (updated) |
|---|---|---|
| Sharded DiskANN (`vectorIndexShardKey`) | **Public preview**, since April 2025. No GA notice: an Azure Updates search for DiskANN and sharding found GA entries for DiskANN itself but none for sharded DiskANN | Azure Updates 489627 (2025-04-23); [Sharded DiskANN](https://learn.microsoft.com/en-us/azure/cosmos-db/gen-ai/sharded-diskann) (2026-04-27), which carries no status label |
| Filtered vector search with DiskANN | **Public preview**, since May 2025. Routes a filtered search to its shard when the filter names the `vectorIndexShardKey` | Azure Updates 491237 (2025-05-20) |
| DiskANN in Azure Cosmos DB for NoSQL | Generally available | Azure Updates, November 2024 |
| Spherical quantizer | **Public preview**, since May 2026 | Azure Updates 561167 (2026-05-06); [Vector search performance tips](https://learn.microsoft.com/en-us/azure/cosmos-db/gen-ai/vector-search-performance-tips) (2026-05-08): "Currently available in public preview" |
| float16 vector data type | **Generally available**, November 2025 | Azure Updates 523796 (2025-11-18); [Vector search](https://learn.microsoft.com/en-us/azure/cosmos-db/vector-search) (2026-09-29) lists `float32`, `float16`, `int8` and `uint8`; [VectorDistance](https://learn.microsoft.com/en-us/cosmos-db/query/vectordistance) (2026-04-15) lists `Float16` |
| Vector search with hierarchical partition keys | Supported, but the vector-search, sharded DiskANN and performance-tips pages all ask users to email the Cosmos search team to configure the account | Same three pages. The route's reliability is N6 |
| Changing vector policies | Still contradictory: the vector-search and performance-tips pages say a vector policy or index can be dropped and added back; the [indexing policies](https://learn.microsoft.com/en-us/azure/cosmos-db/index-policy) page (2026-09-21) says they "are immutable after creation" | Invariant 10 (treat as permanent) stands |

What follows:

- **This configuration uses preview features** (N5). Sharded DiskANN gives each library its own vector index; removing its shard key alone leaves the preview spherical quantizer in place. The later direct ablation (E68) separates sharding's measured RU saving from flatness: scoped searches stayed flat in both layouts, at materially higher RU without the shard key. E2's different source layout was indirect evidence for this question.
- **float16 is supported** (N10 corrected). The risk recorded in E17 is operational, not one of support status.
- The performance-tips page recommends `quantizedFlat`, not sharded DiskANN, for tenants of up to about 50,000 vectors, and sharded DiskANN with the shard key set to the partition key above that. Most libraries here will be small. Whether a library-sharded DiskANN index serves small libraries as cheaply as Phase 0's `QuantizedFlat` reading suggests, at many libraries, is a Phase 4 measurement (`build-plan.md`).

## E59: Small-library searches stay scoped from 10 to 1,013 libraries (2026-10-29) · Measured

The first Phase 4 measurement (`build-plan.md`, "`QuantizedFlat` scoping at many libraries"; `capacity/untested-at-scale.md` §6). Record: [`records/scale-probe-20261029.json`](../records/scale-probe-20261029.json). Script: `scripts/scale_probe.py`. E68 subsequently compares fresh split and unsplit arms directly, holding the application query and library-prefix routing fixed. This historical receipt and its original grades remain unchanged.

**Setup.** A disposable database on the serverless demo account, holding the three `cosmos/*.json` containers unchanged (`infra/scale-lab.bicep`), on which the canary passed first. Passages were public DBpedia-entity abstracts with publisher-supplied `text-embedding-3-large` 3,072-dimension vectors, one abstract per passage. Library membership was assigned with a fixed seed, so libraries are not topically coherent. Ten probe libraries of 1,000–5,000 vectors each had 20 questions, each a sentence from one of the library's own passages, embedded fresh. Each search used the API's own query (`render_search`, routed by `partition_key_for` to the library's partition-key prefix) and was run three times per stage, plus once with brute force forced for recall. Only `chunks` was written.

| Stage | Libraries | Passages in the container |
|---|---:|---:|
| 1: probes alone | 10 | 25,000 |
| 2: plus 400 libraries of 50–500 and three of 10,000–20,000 | 413 | 176,599 |
| 3: plus 600 libraries of 30–200 | 1,013 (1,014 with the lag test's) | 243,273 (244,773) |

**Results.**

| Probe size (vectors) | RU per search, stage 1 → 2 → 3 | Documents read | Recall@10 | Brute-force RU |
|---:|---|---:|---:|---:|
| 1,000 | 12.3 → 12.4 → 12.4 | 50 | 0.995–1.0 | about 71 |
| 2,000 | 17.8 → 17.9 → 17.9 | 50 | 1.0 | about 138 |
| 3,000 | 23.5 → 23.5 → 23.5 | 50 | 1.0 | about 205 |
| 5,000 | 34.5 → 34.8 → 34.8 | 50 | 0.995 | about 340 |

(All ten in the record.) Every probe graded **scoped** at stages 2 and 3 by the criteria set before the run: median RU and documents read within 20% (in fact within 1%), Cosmos's index report naming `QuantizedFlat` sharded on `/libraryId`, and recall@10 at or above 0.95. Client elapsed latency stayed in 110–170 ms (the original timer used `perf_counter`, not server execution metrics). Run-to-run RU varied by under 0.1 RU.

**The control.** The same question without the library filter (deliberately breaking invariant 2, in the disposable database only) read every passage: 1,204 RU at 25,000, 8,496 RU at 176,599 and 11,777 RU at 244,773. That measures E5's "priced by the whole container" on this configuration.

**New-library index lag (N12).** A 1,500-passage library written after stage 2 (57 seconds) was served through its index at the first poll. A new container took about 6 minutes (E25).

**What follows.**

- For small libraries on one physical partition, **a search's cost tracks the size of the library searched, not the number of libraries or the container's total content**, measured to 1,013 libraries and about 245,000 passages, five times AI Search's 200-index cap on S2 and S3. This replaces the inference in E3 for this range.
- Within `QuantizedFlat`, cost grows with the library's own size, about 5.5 RU per extra 1,000 vectors, as a scan of compressed vectors should. The source project's 5,450 RU scope-independent `QuantizedFlat` search (E57) did not occur here; that configuration had no shard key.
- `QuantizedFlat` served every probe up to 5,000 vectors. The DiskANN graph was still not observed (N11).

**Not shown.** More than one physical partition (N4); libraries beyond 5,000 vectors at these container sizes; hybrid search (`capacity/untested-at-scale.md` §5); concurrent load and throughput ceilings; tens of thousands of libraries; workplace documents or retrieval quality beyond recall against brute force. The final index wait polled a library of about 200 vectors, which Cosmos reads whole, so it timed out after 30 minutes; the probes were measured after it and the settle period.


## E60: Modular ingestion local vertical slice (2026-10-29) · Local validation

The [assessment](consults/2026-10-29-modular-ingestion-assessment.md) is now followed
by the [local implementation](modular-ingestion.md). No existing query, float16,
permission, vector-policy or authentication invariant was relaxed. The normal
conditional generation publisher is reused instead of the lab's metadata-reset
publisher. Tests exercise complete source reads, job/source/vector binding,
metadata retention, profile snapshots, retry/partial-pair recovery, personal-library
isolation, late deletion/replacement, cleanup reconciliation and independent replay.

Three profiles and a paired creation action extend the existing demo. The custom
complete-strategy slice is Markdown ATX and DOCX main-body headings only. Controlled pairs reuse the same
Microsoft extractor/version/settings and 500/50 limits with enrichment disabled;
Python boundary/embedding orchestration differs from the Microsoft workflow. The
5,000/200 complete Microsoft recipe remains explicit. Generated summaries, full
visual parity and broader structural formats are not implemented by this slice.

The offline workflow transformation uses the same pinned template/hash as the
prior experiment, with shared trusted scope, extraction-only controls and immutable
result staging instead of direct Cosmos writes. New Bicep compiles locally. This
is evidence for code contracts, not Azure runtime/authentication, cost, retrieval
quality, index readiness, model routing or scale. No live resources, tokens or
ongoing scaling measurements were inspected or modified. See the runbook for
unrun cloud gates and measurement exclusions.


Final local checks: **737 full-suite tests passed** on Python 3.14; **41 focused
modular tests passed** after the final bridge query-parameter change. The latter
includes the new noncredential `api-version`/SAS-refusal regression. Fourteen
existing TestClient deprecation warnings remain. Ruff lint/format, diff and
reference-privacy checks passed. Both new Bicep files compiled. The exact pinned
Microsoft source hash and generated Standard ZIP contents were verified offline.
The worker image and Streamlit UI were not run interactively; no live Azure/model
or distributed consistency result is claimed.

## E61. Isolated modular-ingestion cloud validation and overlap correction

2026-10-29. Follow-up to E60 on the separate ingestion branch. Dedicated Azure
Cosmos/Blob/Service Bus/model resources, registry, warm Container Apps worker and
Logic Apps Standard workflow were used. Existing scale-measurement resources were
not used or changed. The API remained localhost-only. The sanitized receipt is
[modular-cloud-20261029.json](../records/modular-cloud-20261029.json); originals,
identifiers, packages, model captures and cleanup manifests remain private.

The mandatory 1,500-real-chunk canary passed before application ingestion. The
vector index engaged after about 215 seconds; 20 vector queries had median 15.07 RU
and recall@10 of 1.0 against exact search. Twenty hybrid questions produced 20
distinct rankings. Canary rows were purged. These are index diagnostics, not
answer-quality or ingestion-provider superiority evidence.

All three profiles ingested identical copies of two public DOCX draft impact
assessments. The complete recipes produced 45 current, 371 custom and 5 Microsoft
chunks. The custom adapter retained authored DOCX ancestry and granular source
blocks; Microsoft's complete recipe retained one provider-text section per file.
No generated summaries or visual parity are claimed.

Review also closed a cleanup configuration gap: a schedule containing only the
initial pair IDs would miss later demo creations. The job now discovers canonical
UUID library prefixes with Blob delimiter listing, including scopes recreated by
late writes after deletion. It sends ordinary single-library reconciliation messages;
no cross-library chunk query or new container is introduced. Explicit retained IDs
remain supported. Sweep capacity at scale is not established by this small test.

**A live comparison defect was corrected.** Microsoft's `ChunkText`
[`PageOverlapLength`](https://learn.microsoft.com/en-us/azure/logic-apps/parse-document-chunk-text)
is characters, not tokens. E60's 500/50 control was therefore not equivalent.
Recipe revision 2 records `overlapCharacters` separately; complete Microsoft uses
5,000-token targets / 200 characters, while controlled pairs use 500-token targets
and zero overlap on both sides. Fresh controlled pairs had equal complete extracted
text digests and the same tokenizer/model, producing 41 custom and 38 Microsoft
chunks. Actual Microsoft retokenized maxima reached 5,001 and 501 respectively;
the UI reports actual distribution and explicit settings, not an exact measured
ceiling. Frozen older recipes remain immutable, display corrected units and cannot
pass the new controlled replay guard. The shared workflow retains their execution
semantics explicitly.

The worker uses managed identity and a digest-pinned image. Model versions are
pinned with auto-upgrade disabled. Workflow Standard quota was unavailable in the
worker region, so the workflow runs in another region; timing comparisons cannot
isolate implementation speed. A second unused environment was scheduled for
removal. The active worker/workflow remain available for the isolated demo.

Authentication was tested on a healthy route: authorized worker ingestion succeeded;
anonymous, invalid-token and wrong-audience requests returned 401; a different
managed identity with the same audience returned 403. SAS triggers are disabled.
Following explicit user approval, EasyAuth uses `AllowAnonymous` so Logic Apps can
enforce its downstream token policy. `Return401` prevented runtime-management
access. The initial 404 responses on an unhealthy route were **not** counted as
authorization evidence. Azure also rejected `secureData.outputs` on the generated
Response action; securing inputs only fixed deployment. Six preliminary documents
had 30 recorded failed attempts before normal replacement recovered them. These
failures are retained separately from successful-generation metrics.

The existing replay alternates fresh sessions across pair members with the same
model, questions, instructions and 24,000-token context budget. Two source-fact
cases are repeated twice per pair, with current-profile baseline runs. Several
small libraries still scanned all their rows, so replay is explicitly
`functional-smoke`; the default steady-state readiness gate remains intact.
Prompt/completion/cached/reasoning usage and real rate-limit waits are captured.
The isolated chat throughput cap was temporarily raised from 50,000 to 200,000
tokens/minute during the functional run, with the same pinned model/version; the
private controls record its timestamp. No latency comparison across that change
is valid. The original cap is restored after replay.
The complete Microsoft recipe exposed evidence-budget failures and incomplete
answers; the record separates source-fact review from approximate-vector recall.
No general quality, latency or cost winner is established by this corpus.

Known embedding counters and chunk-write RU are measured. Microsoft connector
embedding counters remain unavailable, as do DI page usage, allocated hosting
cost, workflow billed actions, metadata/cleanup RU and upload-to-index-readiness
time. Chunk/source token counts are estimates. Source snapshots, generation checks
and matched digests are retained; all cloud artifacts are outside the repository.

Broader formats, generated summaries, native/PDF visual parity, multi-replica
publication races, natural late completion across all failure modes, cancellation,
long-running remote jobs and hosted API authentication remain open. Streamlit
AppTest is rendering evidence, not interactive browser/visual QA. The live record
distinguishes a fault-injected late artifact from a naturally reproduced race.

The completed run captured **20 turns**. Assistant review of the two narrow case
requirements found task completion in 2/4 current, 4/4 complete custom, 0/4 complete
Microsoft, 1/4 controlled custom and 3/4 controlled Microsoft turns. These are
small, source-based smoke judgments, **not** general accuracy scores or an
exhaustive citation audit. Failures included omitted later-date rules, inability to
use both files, context/round limits, and answers treating catalogue/outline
metadata as evidence. Routing and budget handling remain open agent work across
profiles; smaller Microsoft chunks improved these particular cases without
establishing a vendor or strategy winner.

Custom live lifecycle checks covered personal-library refusal, complete/subtree
reads, budget refusal without partial source, metadata retag, failed replacement
retaining active source, successful replacement, stale references and purge.
Microsoft checks covered managed worker publication, wrong-agent refusal,
complete provider text, old-source visibility during replacement, concurrent user
metadata, stale-reference refusal, cached-result reuse without resubmission, and
deleting a library while remote processing was active. The frozen revision-1
Microsoft recipe also successfully reprocessed without changing its stored recipe.

After confirming complete Microsoft deletion (zero documents, chunks and blobs),
a real saved workflow result was deliberately reintroduced under that deleted
scope. The scope was absent from the job's explicit ID list. Blob discovery and
scheduled reconciliation removed it in **130.9 seconds**, again leaving zero
rows/blobs and no library. This is a live fault-injection result, not proof of all
natural race timings. The chat cap was restored, the temporary authorization job
and unused fallback environment were removed, and superseded preliminary libraries
were deleted through the normal API. The corrected isolated demo remains running.

Final validation: **752 full-suite tests passed**, followed by **27 focused
reconciliation/lifecycle tests** for the discovery addition. Ruff lint/format,
Bicep compilation, reference-privacy checks and `git diff --check` passed. Fourteen
existing TestClient deprecation warnings remain. Model provider counters are
preserved separately from estimates and unavailable usage in the receipt.

### E62. Agent budget recovery and source grounding safeguards · Measured

E61 exposed oversized compact search responses being mistaken for empty evidence,
repeated failed reads consuming context, and ordinary comparisons using catalogue
descriptions as substantive support. The existing adapter now passes evidence
budgets to search, retains headroom for another file/condition on initial searches,
and retries fewer whole passages without widening scope. Oversized reads recover
bounded passages from the same authorized snapshots; full/selected completeness
stays false. Every attempt retains its charge/latency trace. Normal and terminal
answers enforce context and structural source-delivery guards. Catalogue requests
and actually supplied native-image evidence keep their existing roles.

Live review identified two further mechanical failures. Numeric uses of “figure”
were triggering unwanted visual-repair loops; the intent check now requires visual
context. Neighbors previously had text but no locations, so the model sometimes
borrowed a ranked heading's tiny character span for a neighbor's substantive claim.
The existing scoped query now returns each neighbor's stored location and heading.
A final live probe returned 16/16 neighbors with their own distinct locations.
Legacy missing-location warnings remain. No embeddings, index policy, ingestion
recipe, permission rules or lifecycle fences changed.

The first cloud diagnostic was excluded from quality comparisons: the original
isolated account returned HTTP 500 converting its stored float16 policy, even for
ordinary scoped chunk queries. Catalogue and complete stored-source reads still
worked; new ingestion partly failed. This reproduces E17's observable failure
mode without establishing its cause. A fresh isolated account with identical
container definitions passed all 12 mandatory real-text canary checks: 1,500
chunks, index engagement after 338 seconds, vector recall@10 of 1.0, median indexed
vector charge 15.16 RU, and 20 distinct hybrid rankings. Canary data was removed.
Separate file-container, session-queue, worker and reconciliation scopes protect
old data. The additional Microsoft workflow uses the separate file container;
the original workflow definition and worker-only authentication policy are unchanged.
Real managed-worker ingestion and denial checks passed. The different-principal
job asserted a 401/403 response, but its exact status/claim log was unavailable;
the record does not turn that into a measured 403. Scaling resources were untouched.

The existing replay harness was extended, rather than replaced. It freezes source
metadata, versions, agent/library/tool context and cases; refuses nonempty output
directories; preserves partial runs and explicit interruption status; and removes
attachment credentials. Lexical/body-delivery indicators remain distinct from
semantic judgments. The four public DOCX sources comprise the original two
assessments and two short held-out forms. All 16 copies were ready across eight
libraries. Fixed model/version, source bytes, questions and a 24,000-token budget
were used for the main comparisons. Two replay lanes overlapped; caches and actual
GlobalStandard inference region were uncontrolled. Small application libraries
were functional checks, not independently established steady-state cost tests.

The record is [agent-recovery-20261101.json](../records/agent-recovery-20261101.json).
The first 66 turns used baseline adapter `bd34e78` and fixed adapter `aa5c7fa`:

| Source-based assistant review | Original adapter | Initial fixed adapter |
| --- | ---: | ---: |
| Original two tasks, five configurations | 3/10 completed | 15/20 completed |
| Those turns also passing source-support and citation checks | 1/10 | 8/20 |
| Expanded factual/catalogue/follow-up tasks, three complete strategies | — | 24/27 completed |
| Held-out form/table tasks, three complete strategies | — | 9/9 completed |

Review corrections are retained privately: one comparison was rescored because
its exact expiry date was not a required deliverable (the expiry concept was), and
one neighbor-citation defect was added after inspecting the raw receipt. Raw runs
were not altered. These counts are narrow assistant judgments, not blinded human
assessment, exhaustive citation audits, statistical accuracy estimates or a
strategy/provider winner. The three expanded failures were the numeric-“figure”
issue. Two current-profile held-out answers had limited source support because
empty table cells were not preserved; an extra footer claim also relied on a
generated description without delivered native pixels.

The final follow-up uses adapter/API `6a9966d`, with initial-search headroom,
neighbor provenance and tighter source-rule instructions. Sixteen further 24k
turns completed: **8/10 original tasks**, **3/3 numeric-figure cases** (zero visual
repair calls), and **3/3 held-out comparisons**. Only **3/10** original-task turns
also passed strict source/citation review. Both Microsoft deadline answers missed
the source-1 opening rule; relevant-source retrieval is not guaranteed by receiving
some body text from a file. They avoided the earlier invented date rule, but still
overstated source absence or attribution. Direct complete-source inspection proved
the rule is present in the Microsoft extraction. A separate, unreplicated run at
the demo's 64k default delivered it and answered the requested calculation correctly;
its final reported prompt was 51,134 tokens and it retained a source-2 attribution
caveat. It is not pooled with the matched 24k comparison. Larger context alone is
not a demonstrated general fix.

All **83 completed turns** retained unchanged source/tool snapshots. Model prompt,
completion, cached/reasoning usage and reported waits, plus known retrieval RU,
are recorded separately from estimated source/chunk tokens and unavailable counters.
No dollar costs are inferred. The isolated chat cap was 200k tokens/minute during
these runs and was restored to 50k afterward; the 64k diagnostic was not repeated
under the restored cap. Ingestion/workflow billing and hosting allocations remain
unavailable. Failed/interrupted attempt usage is not inferred from completed turns.

Final local validation: **809 tests passed**, Ruff lint/format, Bicep compilation,
reference-privacy and diff checks passed; 14 existing TestClient deprecation warnings
remain. The existing demo's admin, agent and measurement pages rendered without
exceptions with eight libraries and four creation choices. This is not interactive
visual QA. Remaining work includes reliable claim/citation attribution and
retrieval of unresolved conditions, current-profile table/visual fidelity, broader
formats and long documents, production hosting/authentication and the earlier
remote-race/scale obligations. No general source-grounded-answer guarantee is claimed.

### E63. Controlled answering-model and larger-context comparison · Measured

E62 left two separate questions: whether the answering model was limiting source
use, and whether the 24k diagnostic budget was suppressing evidence that the tools
could supply. The existing replay now supports an optional Azure Responses
adapter, preserving in-memory reasoning continuity with `store=false` and
`truncation=disabled`. It rejects incomplete/unsupported responses before executing
their tools and retains available failed-call counters. Existing Chat Completions
behavior remains the demo default. No ingestion, permissions, lifecycle, query or
index settings changed for this comparison.

The [record](../records/model-context-comparison-20261101.json) contains **100
completed, assistant-reviewed turns** at runtime revision `fde38d2`. Four public
DOCX files and all eight library/source/tool snapshots stayed unchanged throughout.
GPT-5-mini `2025-08-07` and GPT-6.1 Sol `2026-09-29` both used Responses for the
model comparison, with medium reasoning, an 8,000-token output cap and three maximum
attempts. Versions were pinned with auto-upgrade disabled. Temporary deployments
had 200k tokens/minute caps; that throughput setting is distinct from context size.
Runs were serial and model order reversed on repeat two. Equal effort labels and
throughput caps do not establish equal compute. Provider caches and actual
GlobalStandard inference regions were uncontrolled. The tested SDK was OpenAI
3.37.0, available through the optional `comparison` extra.

The initial 68 turns comprise eight mini Chat Completions bridge turns, 40 original
model-comparison turns across all five configurations, 12 held-out form-comparison
turns, and eight mini-only 64k Microsoft turns. After those finished, a separate
32-turn sweep used both models at 100k and 200k on both Microsoft configurations.
Only context allowance changed from the corresponding model/profile's 24k cells;
questions, instructions, tools, per-call read defaults, source generations, search
mode and output cap stayed fixed. The private driver's hash and frozen runtime
hashes are retained in the record. No expected source facts were sent to answering
models. The complete Microsoft strategy still uses 5,000-token chunks / 200
characters of overlap; the controlled Microsoft member uses 500-token targets /
zero overlap, matching the controlled custom settings from E61.

For the original tasks at 24k, mini completed 16/20 and Sol 18/20. Task completion,
source support and citation review all passed in 5/20 and 16/20 respectively.
The matched Microsoft subset gives a clearer context comparison:

| Context allowance | Mini core tasks | Mini all three checks | Sol core tasks | Sol all three checks |
| --- | ---: | ---: | ---: | ---: |
| 24k, Responses | 5/8 | 1/8 | 6/8 | 5/8 |
| 64k, Responses | 7/8 | 1/8 | Not run | Not run |
| 100k, Responses | 8/8 | 1/8 | 8/8 | 8/8 |
| 200k, Responses | 8/8 | 1/8 | 8/8 | 8/8 |

Each cell has two questions × two Microsoft configurations × two repeats.
All **32 larger-context turns received the decisive evidence and completed the
core task, with zero tool or terminal adapter budget refusals**. At each larger
budget, Sol passed all three checks in 4/4 turns per Microsoft configuration;
mini passed 1/4 complete-strategy and 0/4 controlled-component turns. Mini's
remaining defects include attributing source-1's later-date rule to source-2,
unsupported additions, and quotation fidelity. These can invalidate strict
source/citation review without making the core requested answer incorrect.

Tool navigation still produced **15 failed attempts across 14/32 turns**: twelve
`source_scope_unavailable` selected reads (two mini, ten Sol), and three
`document_not_found` scoped searches (mini). Failed request arguments were not
retained, so the precise invalid document selector is unknown. Eleven affected
turns retrieved successfully afterward; three Sol turns already had sufficient
evidence before their final failed read. Zero budget refusals is not error-free
tool use, and these location/selection problems remain follow-up work.

The eight-turn mini transport bridge completed 4/8 tasks with Chat Completions and
5/8 with Responses; all-three passes were 0/8 and 1/8. This measures API mapping
plus reasoning continuity and ran in stages with uncontrolled cache/time effects;
it does not isolate a wire-protocol benefit. Held-out form comparisons completed
6/6 tasks per model, with all-three passes of 4/6 mini and 6/6 Sol. Current-profile
extraction lost empty-cell relationships: qualified answers about received text
can pass without verifying the original form geometry. Larger context cannot
restore missing structure or native pixels.

Direct complete reads after all model runs returned both stored extracted files
in every library role, including source-1's decisive later-date clause in all five
assessment profiles. These checks establish availability through the tool, not
ranking recall or original-document visual fidelity. They also expose payload
differences: complete custom's two-file evidence JSON estimates 92,900 tokens,
versus complete Microsoft's 20,086, for roughly 106k body characters each. Custom
has 627 stored sections versus Microsoft's two; structure/provenance serialization
adds overhead. These are tokenizer estimates for the direct response, not measured
model input, and cannot be treated as a provider cost comparison.
That custom response cannot fit a 100k conversation allowance alongside the existing
prompt and answer reserve. An all-profile capability comparison needs enough shared
capacity for it, or a separately tested response-compaction change. Both Microsoft
full-read representations reconstruct two sections despite their different search
chunk sizes, so successful full reads do not demonstrate chunk-retrieval parity.
Include tasks requiring selective retrieval as well as complete-document synthesis.

The maximum measured input across the experiment was **81,769 tokens**. At a 200k
allowance, maximum inputs were about 51k for each model. The experiment therefore
does not show that 200k is necessary or better than 100k, and does not exercise
genuinely 200k/500k document loads. No 500k run was performed. Only Microsoft members
received the larger-context answering follow-up; direct reads of other profiles
do not replace matched adequate-context model runs. The earlier 24k diagnostics
must not be used to select an ingestion winner. Next, test representative longer
and multi-file tasks across all strategies with adequate shared context; measure
constrained-budget efficiency separately.

Review packages omitted model labels, but coordination exposed some stage context.
These are source-based assistant judgments, not blinded human validation,
statistical accuracy estimates or exhaustive citation audits. A pure safe refusal
has null support/citation judgments, not automatic passes. The record distinguishes
task completion from factual support and attribution, including minor meaningful
changes to direct quotations. Group summaries overlap; do not sum them as separate
turns.

Provider-reported input/output/cache/reasoning usage, observed timings and known
retrieval RU are retained. Missing charges keep total RU unavailable while retaining
the known subtotal. Source/evidence token counts and pending-reasoning reservations
are estimates. Two Sol 100k rate-limit waits totaled 6,005.5 ms; both recovered.
Usage excludes preflight/smoke calls and unreported failed-call counters; direct
capability checks are separate. Azure billed currency cost, ingestion connector
usage and allocated hosting/workflow costs remain unavailable. No cost/latency
winner is inferred.

All three temporary model deployments, including an unused candidate, were removed.
The original deployment names, models/versions, SKU/capacity and upgrade settings
matched their pre-experiment receipt; the original mini cap remains 50k tokens/minute.
The normal demo model/transport and scaling resources were unchanged. Larger-context
Responses runs were not repeated under the original demo cap. Final local validation:
**844 tests passed**, 14 existing TestClient deprecation warnings; Ruff and diff/privacy
checks passed. Broader corpus/format/visual validation, the remaining selector issues,
production hosting/authentication and remote-race obligations remain open.


## E64. Frozen R0 benchmark and bounded baseline — measured

R0 starts from `9738236ce9cb3e5d08624f6dd14f8714be51c0cc` on the modular-ingestion
work. The [manifest/task pack](testing/retrieval-r0/README.md) freezes 12 original
public DOCX files, 48 tasks (32 development/16 held-out), 358 original paragraph or
table-cell regions, byte/text hashes, source relationships and comparison controls.
Raw documents, answers, source snapshots, credentials and environment identifiers
remain private. The four earlier DOCX cases are development regressions; four new
files and a task family are withheld. This policy-focused sample has correlated
sources and does not estimate general enterprise accuracy.

[The baseline receipt](../records/retrieval-r0-baseline-20261101.json) records 36
completed turns on a five-file development corpus: six selected tasks × three
complete strategies × two repeats.
GPT-6.1 Sol `2026-09-29`, Responses, medium reasoning, 8k output and a 200k per-task
conversation allowance were fixed independently of the implementation agent.
Profile order reversed in repeat two. All source/code snapshots and deployment
settings remained unchanged. The [scorecard](../records/retrieval-r0-scorecard-20261101.json)
separates relevant-source delivery, task completion, factual support and citation
accuracy, preserving missing counters and incomplete applicable denominators.

Current completed/supported 10/12 tasks, custom and Microsoft 12/12 each; all
36 passed supplied-file/location citation review. Current lost 32 blank form
cells and asserted blankness in both repeats. Custom selected text retained the
needed grid separators; Microsoft retained literal HTML tables/blank cells.
All six complete-section turns supplied all 71 nonempty original regions in
order, including source headings. Custom missed some auxiliary gold regions even
where the answer remained supported, so full-label coverage differs from task
completion. These are assistant reviews, not blinded human judgments or a provider
winner. Current locations can be broad section starts rather than precise gold
paragraphs. Table results do not prove broad original-format or visual fidelity.

Four custom and one Microsoft per-call read-budget refusals recovered; two
Microsoft source-scope selector errors recovered. Maximum measured input was
94,452 tokens: a 200k allowance is not a 200k-input test. Fourteen provider 429
retries incurred 178,106.2 ms reported wait in Microsoft cells. Tool choices,
cache and actual inference region remain confounders, and missing retrieval
charges leave known subtotals without fabricated totals. No latency/cost winner
is selected. Full raw captures and review reasons are private.

[Local measurement](../records/retrieval-r0-local-baseline-20261101.json) processes
all eight development originals using existing current/custom extraction and
chunking. The long source has 336,603/345,895 estimated body tokens and 862/6,773
chunks respectively, with median chunk lengths 459/40 tokens. Fine source
structure therefore need not imply equally fine embeddings; R2 must test that
choice. The full source cannot fit the frozen 200k allowance and was not cloud
ingested/replayed. Actual distributions and measured adjacent-overlap definitions
are retained rather than presenting configured 500-token targets as observations.

[Runtime/attempt receipts](../records/retrieval-r0-runtime-20261101.json) include
15 source copies, active generations/revisions, actual chunk distributions,
19 completed logical ingestion-stage attempts, profile/embedding pins, inherited
canary incarnation verification and separate API/worker provenance. The three
small cloud libraries have 115/920/9 active vectors including visuals; their ANN
readiness/graph use was not graded. Post-replay full reads completed for all 15
sources and did not warm the replay. Connector tokens, billed costs and hosting
allocation remain unavailable. The temporary answering deployment was removed;
pre-existing model configurations were verified unchanged.

The [scale inventory](retrieval-r0-scale-handoff.md) preserves E59's original
receipt, distinguishes its nominal and actual final inventory, identifies its
one-partition/QuantizedFlat scope and historical grading/first-repeat-recall
limitations, and records the last located owner's completed/deleted-resource
handoff as historical evidence. It does not claim a fresh cloud inventory. R0's
version-2 scale harness checks all repeats, missing/errors/nulls and the written
20%-plus-repeat-spread criterion; it changes no historical result and runs no
new scale load. Multi-partition ranking/fan-out, large-library graph behavior,
concurrency, further format support and lifecycle under load remain open.

Reusable local setup pins dependencies, isolates each worktree's editable install,
and provides automatic setup/test/lint actions without credentials or provisioning.
Fresh/repeated setup and a second-worktree smoke passed. Final validation:
**961 tests passed**, 14 existing warnings; Ruff, format, diff and private-reference
privacy checks passed. [R1/R2/P1 handoffs](retrieval-r0.md) give dependencies,
commands, acceptance criteria and explicit implementation/cloud blockers. All
held-out evaluation and architecture changes remain subsequent work.

## E65 — Separately controlled R1, R2 and P1 pilots (2026-11-01)

Three separate worktrees/branches descend from R0 `a449dc0`. The coordinator
audited controls first, bound actual deployment identity and revision to fresh
before/after management receipts, and reopened saved questions/source artifacts
instead of trusting status flags. All 36 R0 turns re-score unchanged. Local setup
remains credential-free. Cloud measurement windows were serialized on owned
isolated resources; R0 libraries and ongoing scale resources were not loaded or
modified. The [coordinator record](retrieval-stage1.md) gives decisions, review
provenance, cleanup and exact remaining gates.

[R1](retrieval-r1.md) uses a fresh passing canary and unchanged Cosmos policies.
A two-range container held one 1,500-vector library entirely in one range. Forty
full-document-key exact calls form the independent reference; 120 vector calls
across prefix/no-prefix paths and three repeats all achieve top-ten recall 1.0.
The initial score grader incorrectly assumed ascending distance. Its failure is
preserved; read-only reanalysis corrects cosine-similarity order after independent
calculation reproduces 400 exact scores within 2.22e-16. Original calls, vectors,
recall floor and tolerance are unchanged. All 60 hybrid calls visibly contact both
physical ranges; semantic hybrid quality and complete request charge remain
unavailable. The coordinator independently checked scores, all vector top-ten
sets and positive hybrid fan-out. Retain prefix vector routing/current policies.
A library spanning ranges, global SDK merge correctness, large-library graph
engagement, concurrency and hybrid growth remain open. Historical E59 is preserved:
the stricter repeat-spread reanalysis passes RU for only three of ten probes at
each later stage, while all ten retain all-repeat recall and retrieved-row passes.

[R2](retrieval-r2.md) compares exact cosine retrieval with matched extraction,
source coordinates, zero overlap, heading treatment, top eight and whole-block
expansion over all eight development sources and 30 body-evidence tasks. Actual
frozen embeddings reduce vectors from 8,435 to 3,368 (60.07%), while estimated
embedding input falls only about 7.3%. Full labeled-region delivery improves from
14 to 19 tasks, but four tasks lose one baseline region each. The frozen per-task
set-preservation gate therefore fails. This is a lab-only normalized comparison,
not a change to the shipped overlap recipe or a Cosmos/answer-quality result.
The proposed document-summary follow-on includes a matched literal-filename
control. Independent enumeration of all 15 document/task choices proves none
can improve source delivery without loss against that control. Stop this narrow
experiment before summary generation. Vague-file/section navigation, actual
summary cost, refresh/omission behavior and model quality remain unmeasured.

[P1](retrieval-p1.md) adds independent opt-in reference serialization and selector
templates. All 95 saved R0 replies reconstruct exactly; estimated savings of
4.39%/13.73%/1.06% miss the 20% gate. Actual replay uses one new frozen Microsoft
library, three development tasks, three cells and two reversed-order repeats,
with fixed Sol `2026-09-29`, medium reasoning and 200k allowance. Provider-wire
captures bind to scored source replies. Source-based assistant reviews pass all
six turns per cell for completion/support/citations and preserve 2/2, 56/56 and
71/71 required regions, including blank table cells and complete section order.
Independent agents reviewed baseline and format; the coordinator spot-reviewed
selector answers and code. Reviews are not blinded human accuracy estimates.

Actual input totals are 690,926 baseline, 675,202 format and 585,251 selector
tokens. Format saves 2.28%; selectors save 15.29% overall and 19.962% in the target
case, still below 20%. Baseline/format each incur two recovered scope errors;
selectors incur none. Read-budget refusals are 1/2/0 and provider retries 8/12/11.
Maximum actual input is 96,652, not 200k. All tasks finish; differing tool paths,
cache and rate waits preclude latency/cost superiority. Retain current compact
default and independent experimental opt-ins. Recommend selector-only I1
confirmation on the retained foundation, after deployed lifecycle checks and a
predeclared held-out plan. No held-out tasks or R3 comparisons ran.

Combined validation passed **1,050 tests**, with 14 existing warnings, plus lint,
formatting, diff and private-identifier checks. Both temporary model deployments
and the isolated R1 resource group are confirmed removed; original deployment
settings are unchanged. The final three-library/15-document R0 metadata/source-
binding snapshot matches exactly. The new P1 library is retained, and all raw
source/vector/model-wire captures stay private. See the
[validation](../records/retrieval-stage1-validation-20261101.json),
[preservation](../records/retrieval-stage1-r0-preservation-20261101.json) and
[cleanup](../records/retrieval-stage1-cleanup-20261101.json) receipts.

## E66 — Selector-only I1 lifecycle and held-out confirmation (2026-11-02)

Starting from reviewed stage one `d65a225`, I1 changed only the selector option
in its answering comparison. Current physical policies, Microsoft representation
and compact evidence stayed fixed. The [predeclared controls](testing/retrieval-i1-controls.json)
bound all 16 reserved tasks on four original held-out DOCX sources, two repeats
and reversed cell order: 64 independent turns. Sol `2026-09-29`, Responses,
medium reasoning, 8,000 output tokens, three attempts and a 200k task allowance
remained fixed, with storage/truncation disabled. No prompt, case, gold or
candidate changed after the freeze, and no answering run was excluded or rerun.

**Lifecycle preceded answering.** Thirteen [live gates](retrieval-i1-lifecycle.md)
passed in three owned disposable library scopes using actual Azure data planes,
the unchanged managed-identity Microsoft worker and two independent loopback API
clients. They covered dev authentication and personal binding across retrieval
endpoints, foreign/pinned selectors, metadata propagation, stale revision and
generation rejection, replacement/deletion during reads, pre-send enqueue faults,
retry recovery and complete purge. The coordinator independently reopened 94 HTTP
receipts and 13 SDK observations; another reviewer independently audited the raw
evidence. All mutation and direct-storage observations remained in owned scopes.
See the [independent receipt](../records/retrieval-i1-lifecycle-independent-20261102.json).

**Source and answer quality passed; usability improved.** Every cell's 32 turns
passed completion, factual support and citations; all 10 applicable relationship
judgments passed. Each cell delivered 232/232 required region occurrences, including
four explicitly verified placeholder occurrences. Separate reviewers examined
original sources, all answers and actual provider evidence. The coordinator
reproduced the [complete scorecard](../records/retrieval-i1-scorecard-20261102.json)
exactly. All 208 provider inputs were bound to frozen questions, captured compact
tool-sequence prefixes and final canonical source evidence. Baseline unsupported
expansion errors on `r0-38`/`r0-39` were four across both repeats, versus zero with
selector handles; the baseline recovered and still answered successfully. There
were no provider retries or read-budget refusals.

**Efficiency failed its frozen threshold.** Aggregate provider input was 709,160
baseline versus 575,453 selector tokens: **18.8542783% lower**, below 20%. Output
was 12,383 versus 12,764 tokens, with 104 model calls per cell. Serialized
tool-evidence estimates were 404,174 versus 246,884, but this is distinct from
provider usage and reflects changed tool paths under the same compact format.
Summed observed times were 352.83 versus 381.84 seconds. Baseline retrieval RU is
incomplete (397.72 known subtotal); selector RU was 379.80. Cache and backend
placement were uncontrolled. No latency, complete billed-cost, reference-format
or architecture improvement follows from these counters.

**Annotation and evaluation limits remain explicit.** The frozen parser's direct
paragraph text for `d12:p38` and `d12:p43` is empty, while original nested Word
content controls contain underscore placeholders. Review verified the field
positions and delivered placeholder lines, and checked original unticked control
states separately. Empty-string matching or complete-file flags were not accepted
as evidence. An initial private checklist interpretation was corrected before
answer review; the frozen gold and candidate were unchanged. This limitation
belongs in a future benchmark annotation revision. These are unblinded assistant
reviews of four DOCX files, not a human accuracy estimate, proof of statistical
equivalence or metadata/catalogue completeness. The held-out set is now consumed
and cannot be reused as unseen confirmation after tuning.

**Decision and remaining gates.** [The coordinator accepts](retrieval-i1.md) the
bounded source/quality and usability findings, retains selector handles as an
independent opt-in, and preserves the failed efficiency gate. Defaults, physical
foundation and representation remain unchanged. R3 remains unstarted. Production
Entra authentication, broker worker redelivery, sustained concurrent lifecycle
behavior and global immediate revocation were not established by localhost dev
authentication, pre-send faults or two-client barriers. Split-library global
top-k, many-range load, non-DOCX/image workloads, complete cost and controlled
latency remain open. Any future foundation/format finalist still requires its
own justified comparison and the full four-cell integration experiment.

**Preservation and validation.** Fresh library scopes reused the isolated,
canary-validated services; no existing worker or container configuration changed.
Before/after R0 and P1 catalogue/tool/metadata/source-version snapshots match
exactly, and ongoing scale resources were not accessed. All three lifecycle
scopes and the owned temporary answering deployment were removed; local APIs
stopped. The four-source I1 evaluation library remains frozen for reproduction.
The merged checkout passed **1,089 tests**, lint, formatting and a 60-entry private
identifier scan. The exact measured checkout is required for offline scoring;
the broader merged script inventory is deliberately rejected by code-hash guards.
The [review](../records/retrieval-i1-review-20261102.json),
[runtime](../records/retrieval-i1-runtime-20261102.json),
[validation](../records/retrieval-i1-validation-20261102.json),
[preservation](../records/retrieval-i1-preservation-20261102.json) and
[cleanup](../records/retrieval-i1-cleanup-20261102.json) receipts retain sanitized
counts and hashes. All source bodies, answers, credentials and environment
identifiers remain outside Git.

### E66 adoption decision after user review

The user accepts the measured 18.8542783% input saving as a noticeable improvement.
Together with fewer unsupported expansions and no observed quality loss, this
advances selector handles to consuming-agent integration. The frozen numerical
20% gate remains unmet in the original scorecard; it does not disqualify adoption.
This supersedes the earlier efficiency-based recommendation to retain opt-in
status indefinitely. No runtime default, measurement or architecture changes in
this decision update.

### E66 normal-agent integration follow-through

The [merge candidate](i1-selector-integration.md) enables the already measured
selector-handles behavior in the normal consuming client, retaining compact
evidence and an explicit legacy fallback. Historical replay entry points pin
their previous selector mode; consumed I1 questions and frozen receipts remain
unchanged. Local HTTP/adapter tests exercise copied selectors, source pins,
authorization, deletion, budget refusal and legacy compatibility. They establish
integration mechanics, not a new answering-quality or efficiency measurement.
The original 18.8542783% result and unmet 20% target remain unchanged. Live cloud,
production and broader provider/format gates are not closed by this integration.

## E67 — Hybrid quality confirmation prepared; cloud gates blocked (2026-11-02)

The [coordinator report](hybrid-quality-comparison.md) and
[sanitized preparation receipt](../records/hybrid-quality-preparation-20261102.json)
freeze eight fresh complete DOCX sources, 48 questions, 104 original regions and
62 facts. Independent reviewers checked all questions against originals before
any measured retrieval or answering. R0/I1 questions remain development evidence;
this fresh pack had not been consumed at the initial checkpoint. The retained Microsoft layout profile,
accepted selector handles, compact evidence, exact Sol revision, medium reasoning,
8k output and 200k context remain fixed. Query tokenization/default RRF weights
and the required vector-versus-hybrid routing distinction are documented unchanged.

New measurement tools bind query embeddings, original source/generation/metadata,
stored-row ETags, deployed model versions, actual process settings and loaded code.
They preserve every attempt, prevent selective replay and separate initial search,
neighbor expansion, adaptive agent search and complete-file recovery. Source-based
manual judgments remain distinct from string-match diagnostics. No application or
container policy changed. The integrated harness and independently reviewed
failed-scope recovery helper passed 1,205 tests, lint, format and privacy checks.

Preparation reproduced E17's observable failure signature: HTTP 500 converting
`float16` in the stored vector policy, including an ordinary scoped metadata query.
Stored policy readback still worked. Cause is not established. Two atomic creation
attempts for the same replacement target failed with `Invalid capability
EnableNoSQLVectorSearch`, including a retry after the administrator removed a spending
limit. Actual subscription state was `Enabled` / spending limit `Off`, and ARM
template validation passed. A documented two-stage attempt created that same
empty account, but its explicit vector enablement failed with the same error.
Guarded empty-account deletion completed. Independent authenticated HTTP 404s and
the later exact-target verifier confirm absence of that account; the planned
queue and worker are also absent. A different provider-specific 404 format had
stopped an earlier read-only observer; no deletion was repeated or absence assumed.
No database/container, new queue/worker, fresh canary or temporary answering
deployment reached execution. Resource-management delays after subscription
reactivation are documented, but these observations do not establish the cause.

The record includes all 26 observed failed-run ingestion attempts and the known
28,450.86 instrumented chunk-store RU across them, including collision-verification
reads. Three attempts have complete charge visibility, 21 partial and two missing;
18 attempts have broker delivery numbers above one. Provider embedding/retry
meters and billed totals remain unavailable. Frozen
R0/P1/I1 catalogues, source metadata and tools remain unchanged, as do the worker and
actual embedding deployment, including post-billing checks. The eight uploads
produced seven completed plans containing 33 possible chunk IDs; three published
documents reported six chunks, not a verified physical inventory. The reviewed
exact-scope recovery precheck found two chunks and failed on the third with E17,
before any delete attempt. Thirty candidates were not reached. The owned library
remains fenced, with live source/checkpoint data and private archives retained.
Complete cleanup and late absence checks remain unknown; ordinary worker cleanup
and scheduled reconciliation are not validated by this exception recovery.

**Quality conclusion at the 2026-11-02 checkpoint: unavailable.** Zero of 96 direct searches and zero of 192
answering turns executed. There are no paired wins/losses/ties or ranking winner.
Restore healthy same-policy infrastructure and run the committed, unchanged
handoff before further efficiency tuning. At that checkpoint the 48 questions remained fresh. R3,
ordinary healthy-worker cleanup, broker redelivery, broad concurrency/scale,
production authentication and M1 scheduled orphan discovery remain open.

The subsequent [cross-session review](../records/hybrid-quality-consistency-review-20261102.json)
verified the same Azure CLI/compiled-ARM deployment path and materially identical
template/parameters as the successful recovery. It identified missing fresh
data-plane health before ingestion and weaker mounted-workflow binding than M1.
Those become explicit restart prerequisites. It found no M1 cloud overlap or
index-versioning cloud use, and no tool/configuration mismatch explaining the
Azure failures. Frozen benchmark controls and all numerical observations remain
unchanged; the chunk-store accounting label above corrects the earlier write-only
description.

**Restart checkpoint, 2026-11-03:** the [fresh bounded read check](../records/hybrid-quality-health-recheck-20261103.json)
now succeeds against the same container incarnation and policies, including the
exact formerly failing chunk. The [restart receipt](../records/hybrid-quality-restart-20261103.json)
also establishes fresh real-text writes/reads, scoped/vector/hybrid operations,
exact-owned cleanup and late absence, and 19 actual mounted workflow/worker/model
binding checks. No provisioning retry or capability enablement was attempted.
These observations do not establish the cause of recovery or a ranking result.
The executable ingest gate now requires hash-bound current evidence and a declared
partial-ingestion cleanup procedure. Frozen controls and protected snapshots remain
unchanged; the confirmation matrix remains unconsumed at this checkpoint.


**Completed confirmation, 2026-11-03:** the [accepted report](hybrid-quality-results-20261103.md)
and [completion receipt](../records/hybrid-quality-completion-20261103.json) supersede
only the pending quality status above. The cause of Azure recovery and fresh-account
capability provisioning remain unestablished; no provisioning retry was needed.
The same frozen controls produced eight ready originals, 36 chunks, 96 direct
searches and 192 answer turns. This branch was not rebased onto main.

On 40 answerable questions, all-required initial evidence improved from vector
24/40 to hybrid 36/40; expanded evidence improved from 30/40 to 37/40. Initial
macro region recall was 62.08% versus 90.83%, expanded 75.83% versus 93.33%.
Final answer completion/support was vector 80/80 versus hybrid 79/80; citation
accuracy 80/80 versus 77/80. Both appropriately abstained in 16/16 missing-value
turns. Repeats are correlated; this is not 80 independent answerable questions.
The single strict completion difference has a documented lenient sensitivity.
Both arms lost complete-region credit where extraction flattened a definition's
list/qualifier structure; final required-region recall was 99.17% in each arm.
Opaque manual review, independent adjudication and a 9,223-check reporting audit
preceded acceptance. Source recall and answer correctness remain distinct outcomes.

Hybrid's recorded answering input was 4.29% lower, but retrieval RU was higher
and incomplete, and rate-limit waits/caching confound elapsed comparisons. There
is no established final-answer quality gain, billed-cost saving or production
latency result. Keep defaults and retain hybrid as a retrieval-quality candidate;
prioritize source fidelity and a broader newly frozen quality confirmation.
All 48 questions are now consumed. No R3, physical policy or representation change
was made; the accepted earlier I1 18.8542783% benefit remains unchanged.

Only the successful evaluation scope and its temporary answering deployment were
removed, with independent absence checks and protected-scope preservation. Raw
receipts and sources remain in a hash-verified private archive outside Git.
The earlier failed scope remains fenced, its cleanup unresolved. Scheduled orphan
discovery, production authentication/redelivery/concurrency/lifecycle, large-index
engagement and library-spanning-range merge gates remain open. Ordinary cleanup
is not exceptional per-chunk-absence-before-blob ordering or indefinite absence.


## Granular source navigation follow-through, 2026-11-04

The [candidate](granular-source-navigation.md) reuses the separately qualified
source-only repair and adds authored hierarchy plus paragraph/cell/section/subtree
reads in a new custom recipe. This requires new paragraph-level passages and
embeddings; it does not change the completed experiments or select a provider.
Context repair and index versioning remain separate. Local tests exercise actual
API/adapter responses, source relationships, mappings and lifecycle refusal.
Review found and corrected Markdown chapter selection/citation, malformed-artifact
errors and conflicting passage-to-source pointers. Search distinguishes recorded
mapping from expansion-time artifact validation. The validation receipt and
prepared live plan distinguish fake-service mechanics, local token estimates,
unavailable cloud counters and still-unmeasured real-model quality. No live or
larger confirmation outcome was claimed at that preparation checkpoint.

**Bounded live follow-through:** the
[reviewed result](granular-navigation-live-qualification.md) at `821ea25` passed all
ten source publication/navigation/lifecycle gates, with 1,730 local tests. A
qualification-harness defect initially treated Cosmos's two `0.0` to `0` timing
normalizations as an unknown write; cleanup stopped safely. Exact independent
reconciliation and an append-only, same-scope continuation preserved every prior
attempt and usage counter. Final owned absence passed twice, 67.77 seconds apart;
all 14 protected libraries/48 documents remained unchanged.

Six actual GPT-5-mini turns preserved core source facts and human citations. One
obtained cell text through paragraph handles without a complete-cell selector;
another falsely labeled an evidence-unit `sectionId` as `containingSectionId`.
Mechanics and core facts therefore do not establish complete navigation/answer
quality. A subsequent granular read-tool description clarifies cell completeness,
authored-section/document-root identity and citation handling without changing
schemas, sources, other profiles or context accounting. Local tests establish its
delivery and compatibility, not corrected model behavior; hold integration for
two targeted real-model checks in a fresh bounded window. No larger study ran.

The 25 model calls reported 251,828 input/12,403 output tokens; 19 instrumented
tool operations reported 136.97 RU. Local unique tool payloads measured 84,949
evidence-JSON tokens versus 2,086 rendered-source tokens, with 36,216 selector-removal
delta tokens. These non-additive local serialization measurements are not provider
tokens or a complete bill. Substantial response overhead remains; this small pack
does not establish retrieval recall, a provider winner or large-context fit.

**Two-turn behavior follow-up:** the
[separately authorized result](granular-navigation-followup.md), executed at
`753d8b2` with product runtime identical to `83168a8`, demonstrates actual complete-
cell selection and exact named identifier reporting with correct qualifiers and
human citations. It is not two clean frozen-rubric passes: the cell answer includes
unrequested source numbering IDs, and the identifier task performs two
`includeText=false` outline inspections that return no entries, then recovers by
reading the whole document. The granular description omits the ordinary tool's
size-inspection explanation. Hold unconditional integration sign-off for a narrow
contract clarification and actual outline-delivery check; no provider, query or
storage decision follows. Keep response overhead as the next efficiency issue.

Manual review also found that a helper counted outline requests without delivered
entries. Its original observation and manual override are preserved; post-run
`6159ec3` corrects that evaluator and passes 78 local tests without new model calls
or runtime changes. The executed runner passed 194 focused tests. Eight provider
calls used 77,268 input/4,436 output tokens; six instrumented tool operations used
42.80 RU, separately from 1,007.45 chunk-write RU and two embedding requests/102
tokens. Unique tool payloads measured 26,613 local JSON tokens versus 725 rendered-
source tokens; these are not provider billing quantities. Owned absence passed
twice 65.31 seconds apart; 14 protected libraries/48 documents and all 999 prior
private evidence files are unchanged. The two turns are consumed; no rerun,
deployment, merge or larger study occurred.

**Outline-inspection contract repair:** the
[focused clarification](granular-outline-contract.md) addresses the observed
`includeText=false` confusion in the granular tool description, parameter schema
and returned inspection guidance together. False remains a content-free size/
coverage inspection in every mode; true/default is required to obtain outline
entries. Granular inspection replies now provide a same-scope, snapshot-pinned
next-read selector with true and the effective unchanged budget. No ingestion,
stored-source, permission, lifecycle, query or context-accounting change is made.
The next sealed one-turn gate requires actual outline entries, a copied returned
selector, focused source delivery and a correct citation; whole-file fallback
cannot substitute. Earlier results and the separate overhead work remain intact.

**One-turn outline qualification:** product `752d420`, runner `e8326a7`, delivered
four nonempty authored outlines and copied selectors in actual successful model
requests. The model selected a table, then repeated the same table with explicit
subtree scope and a larger response allowance. It never read the required rule
paragraph or immediate section and produced no final answer/citation. The seventh
logical call hit the existing local pacing refusal before provider dispatch:
37k serialized input plus 8k reserved output, separate from the 200k context
allowance. This closes the description/outline-delivery gap, not the complete
navigation qualification. Hold integration; review the route and pacing boundary
before a new bounded check, keeping representation compression separate.

Six physical calls measured 62,474 input/1,391 output tokens with no failed
provider attempts or unknown usage. The product regression passed 1,850 tests;
the final runner/case set separately passed 103 overlapping tests. Source
publication and normal owned cleanup passed; independent absence checks were
65.85 seconds apart, with all 14 protected libraries/48 documents unchanged.
All 999 original and 313 two-turn private evidence files remain unchanged. A
separate post-failure read-only check verified exact model/embedding bindings and
executed code hashes. The [receipt](../records/granular-outline-qualification-20261104.json)
keeps this failed attempt, local estimates and partial usage counters distinct.
No model rerun, merge, deployment or larger study occurred.

## Granular presentation comparison, 2026-11-05

The [opt-in reference candidate](granular-reference-presentation.md) keeps exact
selectors in an application-held, turn-local registry, with ordinary access and
snapshot checks at every use. It changes no ingestion, ranking, context-budget
policy or default. Exact historical reconstruction reduced the 1,324-token
paragraph reply to 620 local JSON tokens and the complete scripted route from
50,592 to 36,010, including instructions, schemas and repeated history. Source
markup remains 11 tokens (7 for the plain sentence). These are local estimates;
history refresh and expired-reference reacquisition costs are recorded separately.

**Hold integration.** In the single bounded real-model pair, compact completed
outline-to-paragraph navigation with the correct citation. Navigation received
only its first outline, made five malformed reads and one unavailable-search
detour, and ended with a grounded refusal. Review found schema/resolver
inconsistency and recovery guidance naming replaced selector fields. The trace
does not establish the cause of each choice. Safer reference binding and lower
serialization do not establish model usability or completed-task efficiency.

The [receipt](../records/granular-reference-presentation-20261105.json) records
14 provider calls, 90,620 input/5,343 output tokens, no pacing refusals, retries
or unknown usage, and 2,065 passing local tests. Source stores were local: cloud
retrieval RU and fresh cloud lifecycle behavior were not measured. All earlier
evidence remains unchanged. Private archives and resource closure were verified;
no cloud data resources were created. No rerun, merge, deployment or larger
study occurred. Align reference invocation and recovery before a fresh check.

**Reference invocation and delayed-turn follow-up:** the
[contract repair](granular-reference-contract-repair.md), product `20e461f` and
executed runner `4bb1fb5`, aligns schemas, nested guidance, accepted argument
shapes and executable recovery. All 2,091 repository tests pass; the earlier
sandbox socket failures and successful loopback-enabled rerun are preserved.
The unchanged initial source/question and one declared six-turn comparison
demonstrate valid navigation actions plus actual expired-reference rejection and
authorized reacquisition. Navigation's initial and delayed tasks both pass fresh
focused source, completeness, citation and no-ID criteria. Compact obtains the
correct source/answer in both tasks but prints unsolicited internal identifiers.

The [receipt](../records/granular-reference-contract-repair-20261105.json) reports
24 provider calls with complete usage. Initial input falls from 48,677 to 36,564
(24.88%); including acknowledgment and forced expired-bookmark recovery, navigation
uses 96,521 input/3,253 output versus compact 60,149/2,822. The 60.47% input increase
reflects this chosen persistence/recovery route; it is not a general registry cost
claim. **Hold general integration for cross-turn efficiency**, separately from
the successful contract repair. Evaluate an explicit pinned follow-up bookmark
without reviving stale references before adoption. All preceding evidence is
unchanged; closure and private archives are verified. No new cloud data resources,
model rerun, merge, deployment, context-accounting change or larger study occurred.

## E68: Library sharding lowers scoped RU; both scoped paths stay flat as unrelated libraries grow (2026-11-11) · Measured

The direct E59 ablation used two fresh disposable databases on the original
serverless account. E59's original disposable database was gone, so the split
arm was rerun alongside the unsplit arm. Record:
[`scale-ablation-20261111.json`](../records/scale-ablation-20261111.json).
[Full tables](scale-ablation-results.md) cover every probe, stage, arm, numerical
RU drift and the matched-control question; the JSON receipt also retains repeat
medians and ranges for RU, retrieved documents and client latency. The
[predeclared protocol](scale-ablation.md) remains unchanged.

**Four cases, with the main query held fixed.** The split arm retains
`vectorIndexShardKey: ["/libraryId"]`; the unsplit arm removes only that property.
Stored-definition readback verified that single difference. Both filtered arms
keep `c.libraryId = @libraryId` **and** `partition_key=[libraryId]`. Each arm also
has a global negative control that omits both. These four cases measure the
scoped/global contrast within each layout and the shard-key contrast between
layouts, holding each request shape fixed for the latter comparison.

**Inputs and execution.** Both canaries passed before scale loading and their
temporary rows were removed. The run reused E59's ordered public abstract/vector
corpus, seed 20261029, ten probe sizes of 1,000–5,000 vectors and twenty questions
per probe. E59's private question vectors were unavailable: source-sentence
selection was reconstructed deterministically, embedded once and shared between
the fresh arms. Source, question-vector and ordered-input hashes were verified
unchanged after execution. The old E59 receipt's hash is retained in the new
record. Python 3.14.3 and `azure-cosmos` 4.17.1 were fixed; embedding model
`text-embedding-3-large`, revision 1, remained unchanged before and after.

Each arm/stage ran 600 ANN searches, 200 forced-exact references and three global
controls. That is 3,600 ANN calls, 1,200 exact references and eighteen global calls
across the pair, with no measured search errors. Recall uses all three ANN
repeats against the corresponding exact result. Primary SQL is unmodified
`render_search`, `TOP 10`, float16, routed by `partition_key_for`: the application's
candidate query for requested `top=5`. E59 additionally projected a distance score;
its historical control ran once per stage and its published recall used the
first repeat. The fresh pair avoids treating those historical differences as a
single-variable comparison. All three stages had one observed physical range
per arm; measured inventory matched 10/25,000, 413/176,599 and 1,014/244,773
libraries/vectors, including E59's extra 1,500-vector lag library after stage 2.

**Observed RU, not only a tolerance grade.** Filtered RU ranges below span the ten
individual probe medians, not a pooled-query median. A probe median is the median
over questions of their three-repeat medians. Drift compares each probe with its
own stage-1 median; the factor compares corresponding unsplit/split probe medians.

| Stage | Split filtered RU range | Unsplit filtered RU range | Split RU drift from stage 1 | Unsplit RU drift from stage 1 | Unsplit / split RU factor | Split global RU | Unsplit global RU |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1: 25,000 vectors | 12.03–34.21 | 70.42–143.03 | reference | reference | 4.18–9.59× | 1,203.87 | 15.38 |
| 2: 176,599 vectors | 12.22–34.50 | 70.42–143.26 | −1.242% to +1.579% | 0.000% to +0.203% | 4.15–9.71× | 8,501.07 | 20.20 |
| 3: 244,773 vectors | 12.22–34.50 | 70.42–143.26 | 0.000% to +1.579% | 0.000% to +0.203% | 4.15–9.58× | 11,779.51 | 22.81 |

Both filtered arms stayed flat within the predeclared 20% descriptive band. The
unsplit arm was materially dearer at every corresponding probe/stage, so the
observed category is **flat but dearer without sharding**. Every probe's
twenty-question mean recall@10 in every ANN repeat was **0.995–1.000** in both
arms. Filtered searches reported **QuantizedFlat in both layouts**, with
`/libraryId` in the split index's shard report and no shard key in the unsplit
report. Split probe medians retrieved 50 documents throughout; unsplit medians
retrieved 50–1,000. Across all stages, per-probe median client elapsed times were
90.40–137.55 ms split and 106.05–182.75 ms unsplit. These are client timings,
including retries, not server latency or full API-response time.

**The omission penalty depends on layout.** The split global controls retrieved
every row; available index headers reported no utilized vector index. The unsplit
global controls retrieved 50 documents and reported **DiskANN** in all three
available index headers per stage. Other HTTP responses lacked index headers,
so global-control diagnostics are partial; an observed mode is retained without
assigning the missing headers to an inferred request type. Global-control recall
was not measured. Unsplit global-control median RU rose 15.38 → 20.20 → 22.81
(+48.309% final-stage drift); the flatness finding concerns the library-scoped
requests.

For the same first-probe question vector, split global/filtered RU ratios were
**100.07× → 695.10× → 963.17×**; unsplit ratios were
**0.218× → 0.286× → 0.323×**. These divide the matched question's three-repeat
RU medians. The global request also projects ID only, while the filtered request
uses the application projection, and both equality and partition-prefix routing
are removed together. This is a comparison of those request shapes within each
layout, not a SQL-predicate-only effect. It neither relaxes the library-isolation
invariant nor establishes global-search quality.

**Cost, time and checks.** Recorded loads across both arms wrote 489,546 vectors
for 44,979,275.12 RU. Total known recorded request charge was 46,023,739.65 RU,
about **$11.51 at the planning rate of $0.25 per million RU**, not an invoice or
verified account-specific price. Some canary CRUD/cleanup and SDK-hidden calls,
plus storage, hosting, bandwidth and model charges are excluded. Timed write
batches totaled about 5h34m across the pair. Filesystem timestamps place the
measurement run at about 6h35m and provisioning-through-execution at about 7h;
these are local timing observations, not provider timestamps. Independent
recomputation passed for all three stages; source/input hashes and model metadata
were preserved. Both disposable databases are retained pending the user's
separate deletion instruction. No production policy or query behavior changed.

**Publication sentence:** For these 1,000–5,000-vector libraries on one physical
partition, application searches using the library filter and partition-key
prefix stayed flat through 244,773 vectors in both layouts, but library
vector-index sharding lowered their RU roughly four- to tenfold and the large
penalty for the measured global control appeared only with sharding.

**Limits.** One fresh index build per arm and three query repeats do not establish
build-to-build variation or a confidence interval. Probes were loaded before
background libraries. This does not isolate SQL filtering from partition-prefix
routing, test another insertion order, cover libraries larger than 5,000 vectors,
multiple physical ranges, concurrent load, hybrid growth or semantic relevance.
The unsplit global graph observation is not a sharded large-library graph result.
Spherical quantization remains unchanged, so dropping the shard key alone does
not demonstrate an entirely GA configuration. E59's 12–35 RU result rests on its
sharded configuration; flatness itself was also observed in the new unsplit arm.

## E69: Sharding lowers scoped RU in two windows; savings at 50k/100k stay below 5k (2026-11-13) · Measured

Both full twenty-question windows found lower median routed RU with sharding at
the tested 50k/100k scopes, with absolute savings below each window's 5k control.
Both layouts reported DiskANN. The separately approved full late comparison is
recorded below alongside the initial window and the intervening sentinels.

At the common final inventory, the initial twenty-question routed measurements
saved **60.97 RU/search at 50,000 vectors** and **28.075 RU/search at 100,000**
with library vector sharding. Those absolute savings were 43.94% and 74.19%
smaller than the 108.76 RU saving at the final 5,000-vector control. Both
mandatory points met the predeclared conservative **shrunk** criterion. The
later fixed-question check changed some RU values materially while the observed
DiskANN modes persisted, so these initial results do not establish settled
steady-state savings.

Record: [scale-ablation-large-20261113.json](../records/scale-ablation-large-20261113.json).
[Full measurement tables](scale-ablation-large-results.md),
[approved protocol](scale-ablation-large-library-protocol.md) and
[exact-reference repair addendum](scale-ablation-large-reference-repair.md)
preserve the method, coverage, provenance and limits. E68's entry, receipt,
tables and protocol remain unchanged.

**Setup and scope.** The retained E68 split and unsplit containers received the
same 185,000 unused public abstracts and published 3,072-dimension
vectors per arm: mandatory 50,000- and 100,000-vector libraries, then the optional
10,000 and 25,000. Assignments used seed 20261029 and ten passages per synthetic
document. The new libraries are nonnested and have different passages and
questions. Optional inclusion was decided from load cost/rate forecasts before
large-library search outcomes were observed. The same frozen twenty questions
per library and query vectors were shared between arms; the existing 1,000 and
5,000 probes reused E68's questions. Only the new questions were embedded.

Both arms held **429,773 vectors / 1,018 libraries on one physical range**, with
the same data and policies apart from the vector-index shard-key property.
Float16, cosine, spherical quantization, indexingSearchListSize 300 and query
defaults stayed fixed. Primary requests used the unmodified application candidate
query for requested top=5: TOP 10, the application projection, library equality
and the library partition-key prefix. This measures the Cosmos call, excluding
full API authorization, query embedding and visibility work. Every library had
twenty questions, three ANN repeats and one forced-exact reference per question
and arm. All primary library measurements used the same final inventory; separate fresh
pre-load small controls measured drift. A shared quiet
period, three stable readiness polls and five minutes of settling preceded them.

**Initial routed results.** RU is the median of each question's three-repeat
median, across twenty questions. Saving is unsplit minus split RU/search.

| Library vectors | Split RU | Unsplit RU | Saving RU | Unsplit/split | Reported mode, both arms |
|---|---:|---:|---:|---:|---|
| 1,000 | 12.22 | 70.51 | 58.29 | 5.770 | QuantizedFlat |
| 5,000 | 34.50 | 143.26 | 108.76 | 4.152 | QuantizedFlat |
| 10,000 | 8.68 | 292.08 | 283.40 | 33.650 | DiskANN |
| 25,000 | 9.17 | 146.73 | 137.56 | 16.001 | DiskANN |
| 50,000 | 29.89 | 90.86 | 60.97 | 3.040 | DiskANN |
| 100,000 | 32.53 | 60.605 | 28.075 | 1.863 | DiskANN |

The 5k saving's conservative observed range was 108.760–108.765 RU. For each
larger point, the protocol subtracts the largest split run median from the
smallest unsplit run median, and vice versa, then evaluates all four endpoint
quotients against the 5k range. These are repeat descriptions, not confidence
intervals or independent index builds.

| Vectors | Saving minus 5k RU | Saving change | Conservative saving/5k range | Predeclared outcome |
|---|---:|---:|---:|---|
| 10,000 | +174.64 | +160.57% | 2.573990–2.627023 | grew |
| 25,000 | +28.80 | +26.48% | 1.215970–1.278181 | grew |
| 50,000 | −47.79 | −43.94% | 0.534731–0.569373 | shrank |
| 100,000 | −80.685 | −74.19% | 0.246311–0.272205 | shrank |

The 50k saving range was 58.160–61.925 RU and the 100k range 26.790–29.605 RU;
both proportional ranges lie wholly below the 0.8 shrink boundary. The optional
points' ranges lie wholly above the 1.2 growth boundary. This is a nonmonotonic
set of measured workloads, not proof that increasing the size of one library
causes its benefit to shrink. The separate twofold cost-ratio bar passed at 50k
and failed at 100k. The latter still saved 28.075 RU/search; it is neither RU
equivalence nor absence of an advantage.

Every routed and no-prefix filtered repeat met the mean recall@10 floor of
0.95; the lowest repeat mean was **0.98**. At 50k the split/unsplit means were
0.980/0.985; at 100k, 0.995/0.990. Passing the floor does not mean identical
accuracy or minimum per-question recall. Routed searches retrieved 50 documents
except the unsplit 1k probe, which retrieved all 1,000. Main client latency
medians at 50k were 111.85/183.20 ms (split/unsplit), and at 100k,
122.45/146.75 ms. The full tables retain every size's latency and run ranges.

DiskANN was reported at every tested new 10k–100k scope in both layouts,
including the library-sharded arm. The old 1k/5k scopes remained QuantizedFlat.
This observes library-scoped graph use; it does not identify an exact or universal
crossover. Fresh pre-load versus final RU drift was **0% for both small probes
in both arms**, with unchanged retrieved counts and accepted recall. Large
libraries were measured only at the final inventory, so their flatness as
unrelated background grows remains untested.

**Routing and the shared global control.** The no-prefix phase retained all
twenty questions for 5k, 50k and 100k in both arms; none of the first-question
measurements triggered the whole-container-read fallback. With prefix omitted,
median RU was 33.78/142.54 at 5k, 23.56/86.11 at 50k and 25.675/55.11 at 100k
(split/unsplit), with 50 documents retrieved and accepted recall throughout.
These requests retained the same SQL, projection and library equality. They ran
last, so route RU and latency are confounded with phase order, cache state and
index age; later RU movement strengthens that limit. This diagnostic was not
repeated in the supplementary epoch below.
The equality names the first hierarchical-key component; on one physical range,
no explicit prefix does not prove no implicit partition pruning.

The one fixed global question cost **20,681.92 RU**, read **429,773 documents**
and had recall **1.0** with the split configuration; the unsplit control cost
**23.86 RU**, read **50** and had recall **0.9 in every repeat**. It is one shared
observation at the final inventory, using an ID-only projection and neither
library filter nor prefix, with its own eligible answer set. It is not a matched
global counterpart to every library's twenty questions or a quality-equivalent
comparison at the 0.95 floor. Available split data reports named no utilized
vector index, but continuation data headers were partly missing; no exclusive
mode assertion follows. The unsplit global control reported DiskANN. Partial
headers and global recall failures remain explicit in the record.

**Exact-reference pagination repair.** The first unsplit 25k forced-exact call
returned twenty distinct candidates across two HTTP responses despite TOP 10.
The guard stopped the run; its 1,687.80 RU, 25,000 documents read and 5,215.1 ms
remain recorded. Taking its first ten would retain only eight of the independently
calculated nearest ten. The separately bound repair kept every original query,
route, raw observation, charge, phase order and clock. It exhaustively checked
**all 322 exact candidate unions**, including those already returning ten, against
local float16 cosine truth; **86** unions contained more than ten candidates
(raw counts 10–50). Only exact references received separately derived top-ten
IDs after complete candidate coverage and an unambiguous boundary were proven.
ANN results were not repaired or selectively rerun.

Primary truth rounds published corpus values to float16 without corpus FTZ,
uses the frozen FTZ query cache and float64 cosine arithmetic. The minimum
primary tenth/eleventh margin was 9.245×10⁻⁶, above the 10⁻¹⁰ guard. Corpus-FTZ
sensitivity changed none of 121 reference top-ten sets; unrounded float64 changed
one question's set. Every candidate union covered both sensitivity variants.
This bounds a precision difference; it does not prove identical floating-point
arithmetic in every service implementation.

**The delayed observation is separate from the twenty-question result.** Fresh
late inventory, policy and physical-range checks passed without further writes.
All **42** delayed queries started **12.0756–12.1296 hours** after the original
last-write upper bound; the immediate sentinels had started 1.5104–1.5545 hours
after it. Each set contains the same question ordinal 0 per measured library and
the fixed global question, three repeats per arm.

| Scope vectors | Split immediate → late RU | Unsplit immediate → late RU |
|---|---:|---:|
| 1,000 | 12.23 → 12.23 | 70.52 → 70.52 |
| 5,000 | 34.51 → 34.51 | 143.17 → 143.27 |
| 10,000 | 8.53 → 12.19 | 236.49 → 249.67 |
| 25,000 | 9.23 → 19.00 | 113.43 → 124.19 |
| 50,000 | 28.41 → 10.18 | 109.20 → 130.40 |
| 100,000 | 28.71 → 27.47 | 55.09 → 60.79 |
| Global, shared | 20,681.90 → 20,686.90 | 23.28 → 23.93 |

Observed modes, retrieved counts and recall were unchanged in those sentinels.
Filtered sentinel recall was 1.0; unsplit global recall stayed 0.9. Split RU moved
**+42.9% at 10k, +105.9% at 25k and −64.2% at 50k**, with DiskANN still reported.
Unsplit 50k/100k moved +19.4%/+10.3%. The cause is not established. These material
changes narrow steady-state claims: the late single-question observations neither
replace the twenty-question primary medians nor establish the late full-suite
benefit. A client connectivity or sleep transition was reported between windows,
which also limits attribution of cross-time client-latency differences to index aging.

**Cost, completion and limits.** The extension recorded **35,008,768.41 known
RU**, approximately **$8.75** at the illustrative $0.25/million-RU rate, excluding
E68's earlier cost. Loads accounted for 34,008,343.36 RU across 370,000 new writes.
This is a request ledger, not the provider bill: query embedding, incremental
storage and SDK-hidden charges are not fully priced. Initial work took
**6.397 hours**; total execution including the mandatory wait and late check took
**16.944 hours**. Independent main and late recomputations passed with zero
integrity issues, retaining the global quality findings and reference repair.
The two disposable databases remain retained; application defaults and container
policies are unchanged.

There is one nonnested library per new size, different question sets, one retained
build and insertion history per arm, and one physical range at a fixed final
inventory. Size, selectivity, content and query difficulty are not independently
varied. This does not establish large-scope background-growth flatness,
concurrency/throughput, split-library or multi-range correctness, semantic answer
quality, a universal graph threshold or an entirely GA configuration. Spherical
quantization remains unchanged; no configuration migration follows from this run.

**Initial-window interpretation.** On one physical range holding 429,773 vectors, the
initial routed measurements with DiskANN in both arms found library-sharding
savings of 60.97 RU at the 50,000-vector probe and 28.075 RU at the 100,000-vector
probe, 43.94% and 74.19% smaller than the final 5,000-vector saving, while material
RU movement in the twelve-hour sentinels leaves the steady-state advantage
unsettled.

**Separately approved full late epoch (S1).** The changed sentinels did not
authorize an automatic full rerun. The user separately approved the fixed
[supplementary proposal](scale-ablation-large-late-suite-proposal.md): twenty
frozen questions, three repeats, both arms and all six measured libraries,
followed by the same global question three times per arm. All **726 ANN calls**
completed, with no new data writes, exact queries, embedding/model calls or
no-prefix diagnostic. The original S0 record, tables and raw observations remain
unchanged. The [S1 record](../records/scale-ablation-large-late-suite-20261113.json)
and [full S1 tables](scale-ablation-large-late-suite-results.md) bind the new
observations to the parent data, sources and all 322 independently validated
exact-reference proofs.

Fresh inventory/policy checks again found 429,773 vectors / 1,018 libraries and
one physical range per arm. Estimated query starts were **12.9606–13.0592 hours**
after the frozen last-write upper bound. These are a new measurement window,
not a replacement for S0 or a new background-growth stage.

| Library vectors | S1 split RU | S1 unsplit RU | S1 saving RU | S1 unsplit/split | S0 → S1 saving versus each window's 5k |
|---|---:|---:|---:|---:|---|
| 1,000 | 12.22 | 70.51 | 58.29 | 5.770 | control |
| 5,000 | 34.50 | 143.26 | 108.76 | 4.152 | baseline |
| 10,000 | 12.335 | 289.85 | 277.515 | 23.498 | grew → grew |
| 25,000 | 17.365 | 135.825 | 118.460 | 7.822 | grew → held |
| 50,000 | 21.530 | 88.205 | 66.675 | 4.097 | shrank → shrank |
| 100,000 | 26.560 | 58.505 | 31.945 | 2.203 | shrank → shrank |

S1's own 5k saving was 108.76 RU. The 50k/100k savings were **38.70%/70.63%
smaller**, with conservative saving-to-5k ranges **0.572959–0.642102** and
**0.263654–0.313029**, wholly below 0.8. Thus the predeclared finding of a smaller
absolute benefit holds in both full twenty-question windows. This is a comparison
across the tested scopes within each window: the 50k/100k savings actually
**rose 9.36%/13.78% from S0 to S1**. At 25k the conservative range moved from
above 1.2 to within 0.8–1.2, changing **grew** to **held**. The separate twofold
bar now passed at both mandatory sizes; 100k's initial failure remains recorded.

Reported modes and retrieved counts were unchanged: DiskANN at 10k–100k,
QuantizedFlat at 1k/5k, and 50 documents read except the unsplit 1k probe's 1,000.
Every filtered repeat again met mean recall@10 ≥0.98. Individual question/repeat
recall ranged down to 0.8, so the repeat-mean floor is not a per-question
guarantee. The new tables retain all question-level RU, latency and recall
variation. At 50k S1 client latency medians were 138.10/201.40 ms
(split/unsplit); at 100k they were 139.95/179.10 ms.

The shared global control cost **20,686.91/13.89 RU** and read **429,773/50
documents** (split/unsplit). Unsplit recall stayed **0.9 in all three repeats**,
so the two global controls still do not provide a quality-equivalent cost
comparison. The same q0 at split 50k moved from **10.18 RU in the delayed
sentinel to 20.60 RU in S1**, a further **102.36%**; unsplit global moved from
23.93 to 13.89 RU. A twelve-hour wait and unchanged reported modes therefore
do not establish permanent cost stability.

S1 used ANN-only sequencing, whereas S0 interleaved exact references during
the first routed repeat. Time, cache state and phase order are consequently
confounded; the observed differences do not identify an index-maturity mechanism.
There is still one nonnested library per size, different question sets between
sizes, one retained build per arm and one physical range at fixed total inventory.
The finding is limited to two observed full-suite windows. Large-scope background growth,
concurrency, split-library/multi-range behavior and an entirely GA fallback remain
unmeasured. Client/model metadata are inherited from the parent; S1 reused the
frozen query vectors rather than reading a model revision again.

The separate epoch took **659.75 seconds** and added **155,100.24 known RU**,
about **$0.0388** at the planning rate. Combined extension request accounting is
**35,163,868.65 known RU**, about **$8.79**, still excluding the earlier E68 cost
and unpriced storage/hidden charges. The independent audit passed all 726 rows
with **zero integrity issues**, retained the global quality finding and verified
every parent byte unchanged. No application defaults or container policies changed.

**Publication sentence after both windows.** With 429,773 vectors on one physical
range, both layouts used DiskANN for the tested 50k and 100k libraries, and
sharding lowered RU in both twenty-question windows while saving fewer request
units per search than at 5k.
