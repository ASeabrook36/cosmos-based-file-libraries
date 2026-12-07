# A saved answer can reopen its original table

The local reader shows the model a short label such as `[R7]`. The host saves the answer together with the label’s permanent target, the exact data row, and its governing column header. If an editor later changes the table, a click on the old answer can still open the earlier evidence while the library grants access to that revision.

## Try the Portland comparison

The checked-in example contains the actual answer and two citations from question W02 of the blind compact-reader trial. Its library contains nine NOAA station tables. From the repository root, run the following.

```sh
db=records/table-citation-lab-20261206/storage/example.sqlite
answer=answer-c1d6cc06a57f756c2cf65e260d4dd2daf5dc096c04ed2fbeb09b8b6c2773d904
.venv/bin/python -m fli_demo.table_evidence_archive --db "$db" --library-id transfer-noaa answer "$answer"
.venv/bin/python -m fli_demo.table_evidence_archive --db "$db" --library-id transfer-noaa open R7 --answer-id "$answer"
.venv/bin/python -m fli_demo.table_evidence_archive --db "$db" --library-id transfer-noaa open R19 --answer-id "$answer"
```

The second command opens the July row for Portland, Maine, with its header. The third opens Portland, Oregon. To recreate the archive from the bound answer and original Markdown files, use a fresh destination.

```sh
.venv/bin/python -m fli_demo.table_evidence_archive --db ./portland-evidence.sqlite --library-id transfer-noaa save \
  --corpus demo/table_citation_lab/fixture/noaa/originals \
  --binding records/table-citation-lab-20261206/storage/example-binding.json
```

A standalone canonical target from the binding also works with `open`. A short label requires its saved answer ID. The `revoke` subcommand takes a canonical target and revokes the whole source revision in that library. Use the freshly created copy to try revocation.

## The item layout

The local SQLite store uses the pair `(libraryId, id)` as its primary key. Every serialized JSON item includes both fields. A production Cosmos DB container could use `/libraryId` as its partition key and these deterministic IDs. An already-known partition key and item ID support a point read. [Microsoft’s point-read documentation](https://learn.microsoft.com/en-us/azure/cosmos-db/how-to-dotnet-read-item)

| Item | ID | Contents |
| --- | --- | --- |
| Answer | `answer-{digest}` | Model answer with short labels, mapping from each cited label to its canonical target, digest of the original binding |
| Row | Canonical `table1-…` target | Exact Markdown row evidence with source file, SHA-256, section path and line coordinates, plus a header ID |
| Header | `header-{documentKey}-{line}` | The exact original header evidence, shared only by rows in the same file revision and table |
| Source revision | `rev-{documentKey}` | Original document name, full-file SHA-256, access status |

The document key includes the trusted library, document name, and source bytes’ SHA-256. The row’s immutable target binds that key to both its own line and its header line. This preserves distinct headers when the same labels occur in different tables. Reordering or editing the original creates a new revision. An unrelated file added to the library leaves a prior target valid.

The host archivist can construct an unlimited, snapshot-pinned local reader to materialize the bound sources independently of the answering model’s retrieval allowance. It verifies the binding and each target before publishing the answer. Local writes commit as one SQLite transaction. Replaying a successful publish verifies deterministic contents, concurrent writers converge, and a failed publish rolls back every item in the transaction. Reopening checks checksums and source coordinates. A checksum detects accidental corruption. A privileged writer who can rewrite the database is inside the trust boundary.

For Cosmos deployment, the same-partition layout permits transactional batches within the provider’s request limits. Large answers or cross-partition citations require a separate publication protocol. One design to test is to stage immutable items idempotently, then publish a compact manifest conditionally, with rules for revocation races, orphan collection and retention. The SQLite simulation does not exercise Azure transactional limits, consistency levels, request charges, throttling or authorization. [Microsoft’s transactional-batch documentation](https://learn.microsoft.com/en-us/azure/cosmos-db/transactional-batch)

## What sharing costs

These are actual serialized item-body bytes stored in the two SQLite layouts. The baseline inlines the exact same header evidence into each distinct row. Both layouts deduplicate row and answer items. Equality checks compare the full opened receipts in both layouts. Results include answer manifests, retained revision policy items, row provenance, and shared headers or their inline equivalents.

| Workload | Distinct rows | Shared headers | Saved answers | Inline bytes | Shared bytes | Shared-byte change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recorded NOAA answers | 18 | 9 | 10 | 31,052 | 28,187 | −9.2% |
| Recorded Palmer answers | 14 | 6 | 10 | 26,834 | 23,634 | −11.9% |
| Every NOAA row | 108 | 9 | 14 | 155,033 | 104,135 | −32.8% |
| Every Palmer row | 344 | 9 | 43 | 531,825 | 345,538 | −35.0% |
| Synthetic inspections | 1,000 | 20 | 125 | 1,229,627 | 853,687 | −30.6% |
| Synthetic inspections | 10,000 | 200 | 1,250 | 12,316,250 | 8,556,850 | −30.5% |

The recorded cases are the twenty actual compact answers saved by Luna in the sealed NOAA/Palmer trial. Together they used 51,821 shared bytes and 57,886 inline bytes. For the coverage and density experiments, the harness enumerated eligible original rows in deterministic groups of eight citations per constructed answer. No model generated those coverage answers. Saving just one row per header made sharing 11.9–12.7% larger on the real files. Two rows per header made sharing 10.3% smaller in both source families. The crossover depends on the sizes of header evidence, references and metadata.

Selecting a short citation in shared storage made **four keyed reads** for the answer, source-revision access, row and header. Inline storage made three. Opening the canonical target skipped the answer lookup in both layouts. Each measurement used the real public opener and its exact-key SQL reads with checksum and revision validation. The benchmark also captured warmed local file latency, JSON bytes read, and physical SQLite file sizes. SQLite page packing and overflow pages can magnify or hide differences in serialized bytes. Neither local time nor file size predicts Cosmos network latency, billable storage or request units. Full measured results

```sh
.venv/bin/python demo/table_citation_lab/storage/measure.py --verify
.venv/bin/python -m pytest -q tests/test_table_evidence_archive.py
```

The verification rebuilds ten workloads, compares all deterministic measurements, checks byte-for-byte content equivalence via their receipt digests, and reopens the published example archive. Local timing and SQLite physical file size may differ across machines.

## Access and retention

The application must derive library identity and user permissions from a trusted request context. Here `--library-id` is an operator argument within a trusted local CLI. Opening the saved answer checks every bound revision in the same local read snapshot before releasing its text. Opening a single citation checks that revision before returning either its row or its header. The optional `allow_revision(library_id, document_name, source_sha256)` callback lets a host recheck access on each save and read. A committed local revocation blocks later reads and repeat saves of that revision. Reads already in flight use their snapshot. Revocation leaves newer revisions available when their policies allow them.

This implementation archives only recognized compact Markdown table citations. It rejects unresolved labels and recognized raw line-citation groups. Verifying that a narrative contains no additional unsupported or sensitive claims requires a separate answer-level check. The store contains the evidence spans with original-file hashes. Keeping the full original file, enforcing live user identity, publishing permission changes across services, physical deletion, retention and backup expiry require host policy and implementation. Distributing an exported database, answer or offline HTML page creates a copy outside live revocation.
