# List the editions of one source

A search hit can identify which edition answers a question. A connector that supplies stable series and revision IDs can also tell the assistant how many editions the library actually holds. This demo serves both operations locally. The bundled example contains eight complete point-in-time statutory documents and an ordinary reading note.

From the repository root, run the replay with the project Python. The first command needs no embedding model. The second includes the existing hybrid passage and neighbor reader and needs its local encoder.

```sh
.venv/bin/python -m demo.library_transfer.version_mcp.replay
.venv/bin/python -m demo.library_transfer.version_mcp.replay --with-search
```

To connect an MCP client, launch `.venv/bin/python -m demo.library_transfer.version_mcp.service` over stdio. Add `--with-search` to get ordinary library search in the same process. A verified search hit includes a `versionSeriesId`. Ordinary files remain searchable.

| Tool | Arguments to try | Result |
|---|---|---|
| `list_versions` | `{"title":"Finance Act 2003 - Part 1"}` | Four indexed editions dated 2003-04-09, 2003-07-10, 2003-10-01 and 2026-04-01. |
| `list_versions` | `{"series_id":"finance_act_2003__schedule_10_part_1"}` | Four different editions of Schedule 10 Part 1, dated 2003-07-10, 2007-07-19, 2009-04-01 and 2019-02-12. |
| `list_versions` | `{"document":"reading-note.txt"}` | The connector has no verified series for this file. |
| `open_version` | `{"address":"<address from a revision>"}` | The original header containing the title, source URL and edition label. Pass `start_char` and `max_chars` to read a body range. |

A literal title lookup preserves all qualifiers and punctuation. If independent series have the same complete title, the caller receives their IDs and canonical sources. Version labels and source edition dates come from the connector. `observedAt` is a separate optional acquisition timestamp. This release recorded no per-file acquisition dates. The inventory describes what was indexed. Histories can have gaps.

## Wire it into the library

Ingest one manifest from an authorized connector per library. Store the canonical source identity, stable series and revision IDs, display title, version label, optional source date, original SHA-256 and header location. Pass a trusted manifest digest in the library configuration. Each returned address binds the original bytes to the source and library. Replaying it verifies the current bytes, even in a new process. For paged inventories, return `inventoryRevision` as `inventory_revision` on later calls. A changed inventory requires a fresh listing. The local companion accepts UTF-8 originals and verifies every revision in a selected series before attesting its count. [Example manifest](example/connector.json) · Actual stdio and source-verification receipt

For Cosmos, keep one metadata item per connector revision in the existing library partition. Put the series ID on each searchable passage from that file. A hit then supplies the exact key for a paged inventory read. An index on the complete normalized title can return every candidate series when the agent supplies a title. Publish the inventory generation after all its metadata items and original source references are ready. The replay exercises this contract locally.

```sh
.venv/bin/python -m demo.library_transfer.version_mcp.service --originals ./library --manifest ./catalog/connector.json --manifest-sha256 "$TRUSTED_MANIFEST_SHA256"
```

The example contains public sector information licensed under the Open Government Licence v3.0. The original legislation comes from The National Archives through the specified VersionQA-Legal release. Its commit, per-file Git blob, published series information, title, URL and edition label were checked when packaging these eight files. The ordinary note is a demo fixture. [Original release](https://huggingface.co/datasets/VersionRAG/VersionQA-Legal/tree/6490cd770a69ddb451fed57a7cddf8ada9824f16) · [Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) · [Answer study and limitations](../../../records/library-transfer-20261206/versioned-library/native-readout.md)

Across the entire legal release, two separate MCP processes listed all 96 series and reopened all 355 original headers. The manifest occupied 207 KB for 16.9 MB of source, with zero additional embeddings. On a warm local host, 480 inventory calls took 0.7 ms at the median and 4.1 ms at the 95th percentile, excluding transport. A complete listing used a median 474 model-visible tokens. On the 69 earlier legal inventory questions, an existing title matcher supplied the full title. The tool's values matched 67 published references on strict parsing and all 69 after the two documented formatting corrections. This replay measured source lookup. Full release receipts
