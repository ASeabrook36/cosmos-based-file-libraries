# Search a locally expanded passage index

The indexing model reads source passages once and assigns weights to vocabulary terms. At query time the reader looks up the question's word pieces in an inverted index. The tokenization process loads the published tokenizer and static word weights. It needs neither a GPU nor the document encoder's ONNX model. Every result contains an original passage, revision and exact character locations. The reader checks the installed source revision before returning each cited file.

Use the project Python environment and the pinned local assets from the [reader setup](../reader/README.md). The five registered local snapshots are U1, U2, TechA, TechB and Public40. A fresh installation needs the original source fixture and the pinned sparse encoder to produce its passage weights. The previous build cache on this workstation is `/private/tmp/library-public-bench`. The local serving replay verifies a separate directory containing only `tokenizer.json` and `idf.json`.

```sh
.venv/bin/python -m demo.library_transfer.sparse_fields.ingest U1
.venv/bin/python -m demo.library_transfer.sparse_fields.serve U1 'How do I renew my vehicle registration?'
```

The default returns a match and nearby source text within 900 rendered tokens. Add `--passages-only` for isolated passage hits, `--document <installed-name>` to restrict the candidate set to a file, `--budget <tokens>` for a different allowance, or `--query-assets <directory>` for a tokenizer-only asset package. The CLI accepts an original published installation. In Python, `SparseReader` also accepts an explicit corpus directory, a passage-index path and parsed source and index manifests from a matching installation. The query method returns the visible text, locator records and measured token count.

Reproduce the retrieval experiment for an installed panel with the commands below. The first ranking uses the local dense query encoder for hybrid baselines and tokenization and inverted lookup for sparse scores. `ablate` keeps supplemental postings in a separate directory from the original index. The alternative profile experiment reuses frozen passage weights.

```sh
.venv/bin/python -m demo.library_transfer.sparse_fields.retrieve U1
.venv/bin/python -m demo.library_transfer.sparse_fields.grade U1
.venv/bin/python -m demo.library_transfer.sparse_fields.ablate U1
.venv/bin/python -m demo.library_transfer.sparse_fields.grade U1 --words
.venv/bin/python -m demo.library_transfer.sparse_fields.sections U1
.venv/bin/python -m demo.library_transfer.sparse_fields.grade U1 --sections
```

For the whole five-panel report, repeat those commands and ingestion for every panel, then run the following commands. They use the local models, local source snapshots and existing Codex study receipts.

```sh
.venv/bin/python -m demo.library_transfer.sparse_fields.cold
.venv/bin/python -m demo.library_transfer.sparse_fields.serving_replay
.venv/bin/python -m demo.library_transfer.sparse_fields.report
```

[Scores and actual search costs](../../../records/library-transfer-20261206/learned-sparse-fields.md)
