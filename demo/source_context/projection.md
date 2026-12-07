# A durable evidence index for a file library

The local reader can take up to three search hits and return their original source lines, title, section headings, table columns and matching date rows. A saved citation carries the document ID and generation. Replacing a rulebook or its register retires the old citation. Updating the register needs one document write and no edits to the passages it governs.

## Try it locally

From the repository root, run these commands with the project Python environment. The example uses the previously tested Northglass library. `read` verifies the current revision of every original in the saved packet. `manifest` shows how source line numbers, table ranges and authority rows are stored.

```sh
projection_store=$(mktemp -d)
project() { .venv/bin/python -m fli_demo.context_projection_cli --store "$projection_store" --library desk "$@"; }
project create
project sync demo/section_discovery/hard/corpus
project search --agent the study 'Which issue covers a Silt booking stamp from 13 August 2028?' > "$projection_store/packet.json"
project read --agent the study "$projection_store/packet.json"
project manifest --agent the study shore-03.md
```

This query returned three ranked passages and two extra title citations. The integration test below starts with one already ranked body line and verifies a cross-document date row, its own column names and heading ancestry. It also changes that date, rereads the body successfully and confirms that the first packet's register reference is stale.

```sh
.venv/bin/pytest -q tests/test_context_projection.py::test_stable_exact_location_and_dependency_revalidation
```

To try another file, run `project put DOCUMENT-ID path/to/file.md`. Reuse the ID when replacing it and pass `--expected-generation N` for a conditional write. `sync` imports top-level Markdown files under their basenames. A missing local file stays in the index until `project retire DOCUMENT-ID`. Running the following commands against this scratch example retires the register and demonstrates packet revalidation.

```sh
project retire shore-03.md --expected-generation 1
project read --agent the study "$projection_store/packet.json"
```

The last command reports `library_changed`. Passing a list of individual source handles to `read` checks just the named sources. Passing a saved packet also checks the library revision, which detects a newly added register that could change the answer.

## How an existing ranker connects

The local CLI has a convenience passage search based on the demo's original FTS5 ranker. The reusable entry point is `Projection.attach(question, ranked_handles, agent_id)`. For a caller with exact Markdown source offsets, `Projection.bind(ranked_hit, agent_id)` turns the following fields into a handle. The CLI equivalents are `bind` and `attach`.

| Ranked hit field | Meaning |
| --- | --- |
| `libraryId`, `documentId`, `generation` | Upstream identities for the published source. |
| `sourceSHA256` | SHA-256 of the immutable original file bytes. |
| `location.nodeId`, `charStart`, `charEnd` | Existing Markdown node and half-open Unicode character offsets in the BOM-stripped source. Both ends must lie on complete-line boundaries inside that node. |
| Optional `text` | Exact original text for the requested coordinates. A mismatch rejects the binding. |

The result has the original ranked sources first. Each source has a matching handle with the document and projection digests, edition generation, node ID and inclusive line range. Model-facing source text and persisted revalidation handles are separate fields. A production window that only knows its parent block needs additional ingestion coordinates before it can bind a smaller hit precisely. A single read is bounded to 6,000 characters.

## What to store with Cosmos

The existing design partitions searchable data by library and document, stores original bytes in Blob and publishes each document's active generation on its document record. The local simulation uses one SQLite database per library and the same production Markdown parser, original path builder, personal-library permission check and generation visibility function. Its three kinds of data map onto that existing design. [Repository storage and generation model](../../docs/spec.md)

| Data | Scope and retrieval |
| --- | --- |
| Original bytes and structural artifact | One artifact per published document generation. The artifact stores heading ancestry, source lines, table header and body ranges, fenced examples, and source-local register coordinates with their printed labels and bounds. The manifest contains the original and artifact hashes. |
| Candidate governing documents | A library-scoped term index points each printed identifier, explicit filename, or necessary name token to its document. A named join must pass the original reader's source-scope checks before any raw row becomes evidence. Duplicate display names block ambiguous explicit subject links. |
| Passage or evidence handle | Store the revision and exact original coordinate on the ranked hit. Resolve selected rows from the matching active artifact. The same conditional publisher that activates a new generation would bind the artifact and its digest in a hosted implementation. |

A transaction changes only the affected document's artifact, original, term entries and optional local FTS rows. SQLite snapshots keep a search consistent during replacement. A tombstone preserves the generation high-water mark when identical bytes are later re-added. The library revision conservatively invalidates whole-packet caches on any library change. Production integration still needs an explicit consistency contract across Cosmos partitions, Blob version reads and candidate postings.

## Measured behavior

All 76 questions from five previously used libraries produced exactly the frozen reader's ordered source packets. In the merged and scaled libraries, 244 further query executions matched every frozen packet. The audit independently resolved each returned handle back to original bytes and tested the already-ranked-hit entry point. These are retrieval fidelity and timing measurements. Fresh answer accuracy is reported separately.

| Documents | Build, ms | Unchanged sync, ms | Replace one doc, p50 / p95 ms | Full warm search, p50 / p95 ms | Warm attach to ranked hits, p50 / p95 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 45 | 69.2 | 1.04 | 0.84 / 1.38 | 1.65 / 2.43 | 0.78 / 1.21 |
| 128 | 103.5 | 1.90 | 0.86 / 1.36 | 2.66 / 13.23 | 0.93 / 3.47 |
| 512 | 480.4 | 8.66 | 0.83 / 1.36 | 2.68 / 8.03 | 0.85 / 1.81 |

At 512 documents a fresh process's first search took a median 3.63 ms after the interpreter and modules had loaded. Starting a new Python process, searching and exiting took 130.27 ms median. Those eight first-process trials had a potentially warm operating-system file cache. Warm trials measured one call per question in randomized order under shared host load. The 128-document series includes a 198 ms attach outlier. Hosted latency, model response time, throughput under production concurrency and Azure request units require separate measurements. Timing and byte receipts

The first index strategy posted every distinguishing word in a register subject. On 512 documents that brought in a median 473 candidate documents, with a 73.25 ms median full search. For a rule to match a printed full name, all of its distinguishing words must occur. Indexing one such required word per permitted spelling, plus each full code and filename, brought the median to three candidates, with a maximum of eight. Ordered evidence stayed identical across the two runs. The benchmark can reproduce the initial strategy with `--broad-postings`. Broad lookup control

| Documents | Original bytes | Serialized structural and authority bytes | Complete local database bytes |
| ---: | ---: | ---: | ---: |
| 45 | 261,222 | 19,969 | 1,097,728 |
| 128 | 327,321 | 155,293 | 1,679,360 |
| 512 | 635,673 | 786,205 | 4,517,888 |

The 512-document fixture includes hundreds of tiny registers. Each row's textual JSON keys and normalized dates occupy more space than its source line. The local database also stores original bytes, FTS copies and SQLite posting indexes. A hosted size estimate needs actual library documents, serialized artifacts and candidate postings, measured separately from vectors. Full per-object SQLite allocation

A separate encoding experiment rebuilt every expanded artifact byte for byte from its original file plus compact source positions. At 512 documents, plain coordinate JSON used 122,669 bytes. Compressing each coordinate artifact with DEFLATE used 91,118 bytes, compared with 185,474 bytes for compressed expanded JSON and 786,205 bytes for expanded JSON. Rebuilding an individual compressed coordinate artifact from in-memory original bytes took a median 0.091 ms and p95 0.103 ms. The 45-document historical sample saved less, from 19,969 expanded bytes to 10,706 compressed coordinate bytes. These figures cover the artifact payload only. The running durable reader uses expanded JSON. Encoding experiment and per-size timings

## Verification and scope

Ten lifecycle tests cover exact title/table/date/body reads, stable Unicode and CRLF coordinates, UTF-8 BOM handling, process reopen, identical-byte retries, injected mid-publish rollback, conditional concurrent replacement, read/write snapshot isolation, deletion and same-byte re-creation, foreign library and wrong-agent rejection, duplicate display names, hash mismatch and command-line round trips. The historical benchmark separately checks all documents' generation and artifact identities around 20 one-document replacements at each size. [Lifecycle tests](../../tests/test_context_projection.py)

The adapter handles UTF-8 Markdown with authored ATX headings and supported pipe tables. Other formats need their own validated source-coordinate adapters. Queue retries, distributed publication, physical hosted purge, access by external applications, vector ranking and Azure cost remain outside this local simulation.

```sh
.venv/bin/python demo/source_context/evaluation/benchmark_projection.py --output /tmp/context-projection.json
.venv/bin/python demo/source_context/evaluation/benchmark_projection.py --broad-postings --output /tmp/context-broad.json
```
