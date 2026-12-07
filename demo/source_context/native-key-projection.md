# Serve cited workbook rows from a persistent index

An assistant looking up a printed ZIP or destination ID can go directly to the correct workbook rows and their column labels. The index is built when a workbook is imported. Starting a fresh assistant connection opens the existing index. The row result includes the original workbook hash, worksheet and Excel range, so a reader can check every value. A full-library question about policy, prose or a table without a suitable identifier belongs on the [general library front door](README.md).

## Try a lookup with the study

From a checkout with the project’s Python environment, run this offline command. It builds a persistent, small preview and makes a real MCP stdio call.

~~~sh
.venv/bin/python demo/source_context/native_key_demo.py --store /tmp/fli-gsa-preview
~~~

Ask “For ZIP 01840 in FY2026, what name and October lodging rate does the travel worksheet give?” The tool call is `lookup_rows({"field":"ZIP","value":"01840","fiscal_year":2026})`. The returned row says **Andover, $137**, with Meals of $80 in a separate column. The original sheet is `zip26.xlsx`, `Zip Code!A313:T313`, under the header `A1:T1`. The preview’s selected row becomes line 3 of its Markdown projection. Its citation separately identifies physical Excel row 313. The preview marks its coverage as sampled. [Source manifest](libraries/native-travel/provenance/sources.json)

The command prints a working client configuration using the absolute interpreter and store on the machine that ran it. For a JSON-style stdio client, the minimal configuration has this shape. Substitute the actual interpreter path printed by the command.

~~~json
{
  "mcpServers": {
    "gsa-identifiers": {
      "command": "/absolute/path/to/checkout/.venv/bin/python",
      "args": [
        "-m", "fli_demo.native_key_cli",
        "--store", "/tmp/fli-gsa-preview",
        "--library", "gsa-preview", "--layout", "buckets4096",
        "serve", "--agent", "the study"
      ]
    }
  }
}
~~~

This optional server exposes one read-only tool, `lookup_rows`. The tool accepts a literal column and identifier, an optional published fiscal year and an optional table reference. Its `matchedRows` counts rows across the whole matching scope, including duplicates. It returns eight rows per page. A continuation requires the original result ID. The CLI’s `read` command also resolves an individual returned row handle against its original generation. The local server binds its agent at launch. A hosted implementation needs to obtain that identity from its trusted authentication layer.

## Run it on complete workbooks

The five [original-file hashes and publisher links](libraries/native-travel/provenance/sources.json) identify the inputs. With those files already in a directory, the following commands run entirely offline. The importer expects a fresh output directory. The study measured all five source files, including two ZIP editions with 42,358 data rows each.

~~~sh
originals=/path/to/verified/gsa-originals
native=/tmp/fli-gsa-native-full
store=/tmp/fli-gsa-exact-full
.venv/bin/python -m fli_demo.native_source "$originals" "$native"
k() {
  .venv/bin/python -m fli_demo.native_key_cli --store "$store" --library gsa --layout buckets4096 "$@"
}
k create
k sync "$native" --originals "$originals"
k lookup ZIP 00501 --fiscal-year 2026 --agent the study
k lookup ZIP 00501 --agent the study
~~~

The full FY2026 sheet returns `00501`, Riverhead / Ronkonkoma / Melville, Suffolk County, NY, with October lodging of **$155**. Without a year filter the result also includes FY2027, with October lodging of **$163**. Each original is cited to its own header and data row. The ZIP stays a five-character identifier. An empty key cell stays empty, and a caller may inspect the underlying row through the original file. The FY2027 master table and the Word meal table have no eligible printed key for this index. Their original files remain available through the native library’s general retrieval path. [Complete native audit](libraries/native-travel/provenance/full-audit.json)

## What gets stored

| Item | Purpose |
| --- | --- |
| Library authorization and routing catalog | The library gates reads. Its small catalog lists documents with a printed identifier column and the fiscal years verified in their printed titles, headers or rows. A missing or ambiguous year remains explicitly unknown. |
| Document pointer | Stores the active generation, original SHA-256 and blob path, snapshot/map hashes, worksheet labels and citable title, date and header lines. Every supported data and header row retains its physical worksheet coordinates. |
| Hash bucket | The hash of normalized field, literal value and sheet selects a single bucket for each eligible worksheet. The bucket stores the actual field/value for verification and compact row references. The 4,096-bucket option splits exceptionally large buckets into bounded children. |
| Source page | Holds up to 32 exact projected rows, with their original physical row numbers. A match returns only its own row and its shared original title/header/context. Read rows are checked against the requested identifier. |
| Overflow postings | Frequently repeated keys store exact totals and 128-reference pages. A year-limited lookup reads only its requested range. |

A typical single-edition ZIP lookup takes five local logical reads: library authorization, catalog, active document pointer, key bucket and source page. Across both ZIP editions it typically takes eight. Every returned field carries the header and row citations. For a long result, `complete` is true only when the first page contains all matches, every applicable scope has a verified year, and the source coverage is complete. A partial snapshot can show a matching row but cannot establish global absence. Unrelated libraries are isolated. The actual per-key example shows a fully serialized record for `00501`. Its four-number location is worksheet index, projected line, source page and verified fiscal year.

The maximum encoded item is 64 KiB. The catalog and a document's complete header metadata must also fit in that bound. Source pages target 24 KiB of raw rows and the bucket payload target is 48 KiB. Tables with many sheets, wide headers, a very long individual row or a sufficiently large library may require sharding or fall outside these bounds. The flat native parser supplies the supported inputs and rejects ambiguous layouts. It uses distinct, printed identifier fields, including labels such as ZIP and DestinationID. It does not infer a unique identifier from an arbitrary name. [Native importer contract](native-office.md)

## What the measurements show

All three persisted layouts were checked against the original workbooks. The oracle opened the XLSX files separately, read the original labels and physical cell values, and checked every matching row, coordinate and header returned through the lookup. It audited **85,366 physical rows and 1,699,520 original cells** in the three identifier-bearing worksheets. Of these rows, 6,182 contained a leading-zero ZIP, 85,365 had a printed key and one had a blank default ID. Per layout, it read 81,741 edition-specific keys and 41,019 cross-edition keys, verifying 6,787,664 returned cells across all pages. The blank-ID row was checked directly in its source page. The broader original library also contains the unkeyed native sources described above. Exhaustive accuracy receipt

The one-key-per-record version built from the five preexisting native projections in 1.75 seconds. In seven fresh processes the median time to a FY2026 ZIP result was **150 ms**, compared with **3,417 ms** for the original full-table reader that rebuilt its in-memory search index. Its warm median/p95 was 0.095/0.113 ms, compared with 0.114/0.185 ms for the previous reader. Reopening a local database connection inside an already running process and obtaining a first row took 0.244 ms at the median. The original fully built reader serves subsequent warm calls from in-memory postings with zero durable point reads. These local CLI process measurements include import and serialization and use an already warm OS file cache. Process and warm timings

| Layout across the five files | Immutable records | Physical database bytes | Median serialized bytes read for a scoped ZIP | Warm p50 / p95 |
| --- | ---: | ---: | ---: | ---: |
| One record per key | 85,398 | 65,454,080 | 6,601 | 0.098 / 0.110 ms |
| 256 root buckets per keyed document | 4,425 | 26,312,704 | 14,454 | 0.191 / 0.212 ms |
| 4,096 root buckets per keyed document | 15,945 | 30,658,560 | 7,056 | 0.098 / 0.110 ms |

The bucket comparison interleaved 1,000 edition-scoped ZIPs, 250 cross-edition ZIPs, 100 high-multiplicity keys and three missing identifiers across layouts. All three produced identical complete packets in these cases. The 4,096-bucket choice used 53% less physical database storage than separate key records, while reading 7% more serialized bytes for the median scoped ZIP. The 256-bucket choice used still less storage at the cost of larger individual reads. The existing FTS reader used 32,727,040 logical SQLite bytes **plus its unmeasured Python postings and table objects**. The measurement records physical SQLite bytes separately from encoded point-read bytes. The latter excludes the library ACL row, storage-engine overhead and transport. Bucket size is a workload choice evaluated on these same GSA files. Layout comparison

The complete five-source library also served 15 fresh MCP stdio sessions. From process creation through initialization, tool discovery and receipt of the first cited row, median/p95 latency was **149/188 ms**. The equivalent fresh CLI took 160/215 ms through exit. A warm MCP call took 0.346/0.457 ms across 200 calls. The full packets from both entry points matched exactly, including source hashes, original locations, every field and every label. Stdio and staged-replacement receipt

## Replace a workbook while serving readers

The staged writer reserves a new generation conditional on the expected document generation. It creates the sealed, immutable items in bounded batches, certifies every stored item against the source plan, then publishes the document pointer and catalog together. Fresh reads and a previously issued row handle keep seeing the old edition while the replacement is pending. A failed or retried batch resumes its recorded cursor. A superseding writer must explicitly identify the pending generation; a retired source handle fails after the new edition is active. To retract a workbook, use `k retire annual --expected-generation 2`. A sync upserts the supplied native originals. Explicit retirement removes an omitted document from the active library.

The following commands illustrate a single logical document, `annual`, across the FY2026 and FY2027 files. Use a new store directory to keep this replacement demonstration separate from a library that deliberately retains both editions.

~~~sh
store=/tmp/fli-gsa-generation-demo
k create
k put "$native" zip26.xlsx --document-id annual --originals "$originals" --expected-generation 0
k stage "$native" zip27.xlsx --document-id annual --originals "$originals" --expected-generation 1 --batches 3
k lookup ZIP 00501 --fiscal-year 2026 --agent the study
k stage "$native" zip27.xlsx --document-id annual --originals "$originals" --expected-generation 1
k lookup ZIP 00501 --fiscal-year 2027 --agent the study
~~~

In the full replay a separate writer exited after 240 of 5,914 planned records. Its successor resumed after those 240, verified the complete incoming generation, then exposed it in one control transaction. The published FY2026 row and header stayed byte-for-byte identical through certification. After publication the same query scoped to FY2027 returned its original 20 labeled cells and FY2026’s retired handle failed. A separate master document's metadata and every item digest stayed identical. The receipt includes batch sizes and timings, activation latency, obsolete item collection and the replay of an already published plan. Interrupted workbook replay

## Mapping the design to Cosmos

The existing service partitions document records by library and chunk records by library, then document. This prototype reuses its generation visibility, obsolete-generation predicate, library authorization and original-blob naming. A hosted implementation could place the immutable buckets, source pages and overflow postings in the workbook’s existing library/document partition. The compact routing record and active document pointer must be colocated in the same control container and logical partition to share a conditional publication transaction. The library ACL remains in its own existing container. [Service container layout](../../README.md#the-cosmos-containers-in-detail) · [Existing generation rules](../../src/fli/generation.py) · [Cosmos transaction scope](https://learn.microsoft.com/en-us/azure/cosmos-db/database-transactions-optimistic-concurrency)

This demo uses local SQLite transactions for read snapshots and publication. A hosted adapter still needs to verify session-consistent visibility of newly staged immutable items, use ETag-fenced control writes, and retry a multi-partition read if its routing revision or active generation changed during the lookup. The native files remain in the source-file store. The local result gives their original-byte hashes and locators. A hosted adapter also needs to keep access to those originals under the same library authorization. Throughput, storage charges, physical routing and request units require a separate authorized Azure measurement.

The [stage](../../src/fli_demo/native_key_staging.py), [hash-bucket layout](../../src/fli_demo/native_key_buckets.py) and [reader](../../src/fli_demo/native_key_store.py) are independently executable local components. The focused tests exercise source and scope integrity, sampling, retirement, interrupted updates, competing writers, stale paging, bucket splits and damaged records. Replay all three measurements against local full native inputs as follows.

~~~sh
.venv/bin/pytest -q tests/test_native_key_store.py
for name in store buckets staging; do
  .venv/bin/python "demo/source_context/evaluation/benchmark_native_key_${name}.py" \
    --library "$native" --originals "$originals" --output "/tmp/gsa-exact-${name}.json"
done
~~~
