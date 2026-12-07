# Search original files together

This local MCP server searches Word documents, Excel workbooks, plain text, Markdown and static HTML in one directory. An agent gets two tools. `search_library` returns cited passages and short references to available reads. `open_result` can open a Word table, a worksheet cell with its printed headings, nearby original text, or an HTML link with both original source locations.

From the repository root, point the server at a local directory. The project Python environment needs the pinned local MiniLM and tokenizer described in the [reader setup](../reader/README.md).

```sh
.venv/bin/python -m demo.library_transfer.linked_tables.html_production \
  --originals /path/to/your/library \
  --cache /tmp/library-mixed-vectors.sqlite
```

Use the Python executable as the MCP command and the remaining arguments as its argument list. A running server accepts newline-delimited MCP JSON on standard input. To inspect a single search in a terminal, add `--query "your question"`. To compare with passage retrieval or nearby text, add `--mode passage` or `--mode nearby`. All three use the same library and local query encoder. The exact original-format tools and expanded metadata are available with `--full-tools`.

Repeat `--allow-file relative/name.ext` to bind the entire server to an explicit set of original files. Searches, source opens and both ends of a linked read share that snapshot. The optional `document` argument limits an individual search to a named file. Omit it for a cross-file question. When an original changes, the server rejects its old evidence. Restarting builds a new snapshot and invalidates the short references from the prior session. Reading-view lines in initial results lead back to native Word locations, worksheet addresses, physical HTML byte ranges or original text lines through `open_result`.

To give the agent a choice of where to start reading inside a displayed region, launch the optional compact server:

```sh
.venv/bin/python -m demo.library_transfer.linked_tables.html_flexible \
  --originals /path/to/your/library \
  --cache /tmp/library-mixed-vectors.sqlite
```

Its `open_result` tool accepts the displayed `ref`, an optional `anchor_line` within the displayed interval, and an optional `max_tokens`. Omitting the line reopens the original suggested location. A line number identifies an original text line for plain-text or Markdown files. For Word, Excel and HTML it identifies a line in the reading view and the response includes the native location. Eight alternative line choices made by a model reopened the same original evidence as the detailed interface in a separate stdio replay. The added choice has only been tested for source fidelity. Original-file replay

## What gets indexed

The production entry point embeds the ordinary hybrid passages once. It records native headings, regions, worksheet addresses, HTML blocks and literal link destinations as source locations. Those locations allow the agent to open a section, a table row and its headers, or the exact original HTML using the same interface. If the authorized snapshot contains a resolvable hyperlink between distinct searchable blocks, ingestion also builds the ranking index needed to compare its two endpoints against the rest of the library. A snapshot with only external, unavailable or self-only links can still open the original blocks and explain what happened to each link.

The experimental `html_mixed` entry point remains available to reproduce the earlier studies. The production entry point supports its same search arguments, compact and detailed MCP tools, authorization scope, and citations.

On 16 public files, production used 330 new embeddings compared with 1,263 for the experimental build. The ordinary passage index itself needed 330. On the six-file demonstration with 13 eligible links, production used 309 new embeddings compared with 758. The two builds returned identical source evidence, revisions and locations on 108 searches. All 519 tested source reads matched, including Word table, workbook and HTML link reads. [Full storage, timing and source-parity measurements](../../../records/library-transfer-20261206/mixed-production.md)

The compact MCP clients also opened a source on each of the sixteen public files and all four mixed demonstration questions through separate server processes. Every search message, opened text and original source receipt matched after aligning the session-local reference prefixes. Twenty original reopens over stdio

## What the link lookup does

At ingestion, the HTML adapter records each native row, its printed headers, and each literal hyperlink in a table cell or ordinary prose. It resolves a relative path inside the installed file set. A uniquely identified heading can supply its section's original text blocks, a paragraph anchor identifies its containing block, and a file-wide link offers the file's original blocks. Missing targets, duplicate identifiers, unsupported URLs and destinations without attributable prose carry explicit status. The server reads local originals and ignores external URLs.

At search time, ordinary hybrid search runs across all authorized files. If one of the first three passage hits belongs to a document with a verified link endpoint, the reader scores the HTML endpoints alongside ordinary passages from the other file types. It joins two distinct blocks only when both independently rank in the top 32, at least one is in the top three, and their original row, required headers and linked block fit the evidence allowance. It then fills the remaining space with ordinary hits. Each source endpoint is embedded once. Links sharing a destination reuse its candidate block list.

## Replay the mixed demonstration

The replay uses the GNU libunistring index and grapheme-cluster chapter, associated UTF8Proc release notes, an original seed-intake workbook, a Word table, and Project Gutenberg's *The Gift of the Magi*. On the development machine these six exact inputs are available at `/private/tmp/library-verified-mixed-originals-dec06`. The replay also constructs the same library from original upstream files and repository fixtures. Supply the two upstream paths for your own installation. The output path must be new.

```sh
.venv/bin/python -m demo.library_transfer.linked_tables.html_mixed_replay \
  --manual /opt/homebrew/Cellar/libunistring/1.4.2/share/doc/libunistring \
  --competing-notes /opt/homebrew/Cellar/utf8proc/2.11.3/NEWS.md \
  --cache /tmp/library-mixed-vectors.sqlite \
  --output /tmp/library-mixed-replay.json
```

The two MCP surfaces returned identical original evidence on all 12 combinations of four example questions and three retrieval modes. Their four follow-ups reopened identical original bytes, physical coordinates or text locations. The token counts below cover the compact, model-visible MCP text and the complete JSON reply. The latter includes structured source receipts and protocol fields. New-session instructions and tool schemas cost 265 tokens for the compact surface and 617 for the detailed surface. Including initialization requests and replies gives 417 and 769 wire tokens respectively. These are local tokenizer measurements. Model runtime and answer quality were outside this demonstration. Full transport, original revisions and exact evidence

| Unscoped question | Evidence tokens | Detailed / compact model-visible search text | Detailed / compact entire search reply | Detailed / compact model-visible follow-up |
| --- | ---: | ---: | ---: | ---: |
| What does the manual mean by a grapheme cluster? | 889 | 5,421 / 1,061 | 11,191 / 1,590 | 766 / 118 |
| What does the seed-intake workbook record for Harrier Cress? | 897 | 1,925 / 1,019 | 4,337 / 1,424 | 146 / 106 |
| Where are the breakfast and dinner figures in the Word table? | 888 | 4,418 / 1,029 | 9,240 / 1,571 | 516 / 94 |
| What did Della decide to sell? | 894 | 3,998 / 1,038 | 8,263 / 1,476 | 256 / 141 |

The manual example shows a limit of link resolution. The link correctly led from the index row to the grapheme-cluster chapter. The selected paragraph described finding a boundary. The definition, “user-perceived character,” appeared in the ordinary, nearby and joined search packets. Following the right hyperlink did not by itself pick the paragraph that answered this question.

The workbook read returned cell C7, its value 1, the Harrier Cress row label and three levels of printed headers. The Word read identified the original table's header and data rows. The story read resolved its citation to the original text lines.

On the six-file directory, the common indexes took 11.71 seconds to build cold. The additional endpoint index took 2.21 seconds and stored 288 vectors, including 98 ordinary competing passages. It used 442,368 vector bytes and 122,880 SQLite search-index bytes. The 13 verified links used two shared destination collections with 64 memberships, representing 566 possible endpoint pairs. Complete startup took 14.16 seconds cold and 0.40 seconds with the local vector cache populated. The measurements omit parsed-tree and other Python object memory. [Measured cold and warm installations](../../../records/library-transfer-20261206/html-original-mixed-cost.json)

The parser also reopened the original anchor and one native target for all 3,628 resolved links in two whole installed manuals. GNU libunistring contributed 26 files and 1,665 reopens. npm's bundled manual contributed 93 files and 1,963 reopens. These checks establish revision and locator integrity. Original source hashes, unresolved links and timings

## Does the shorter interface transfer to other files?

A separate offline replay issued all 24 registered questions about corporate filings, scientific papers and fiction through both MCP surfaces. All 24 returned byte-identical initial evidence. All 185 available source reads reopened equivalent text, native locations and revisions. The compact interface used less model-visible text on every question. The mean fell from 1,873 to 997 tokens. Mean full request-and-reply wire size fell from 3,942 to 1,487 tokens. Each initial evidence packet contained 864 source tokens on average. Median local response time was 29.2 milliseconds for the detailed reader and 30.3 for the compact reader. These source files were the registered Markdown reading copies. Frozen source identities, protocol and complete actual replay

Seven scientific-paper questions required a second menu page to expose every original-source choice. Charging all seven pages and one identical hash-selected source read on every question still reduced mean model-visible text from 2,350 to 1,376 tokens. The corresponding complete request-and-reply cost fell from 5,048 to 2,151 tokens. The shorter protocol preserves access to every measured source choice. An agent can still choose differently when the information appears in a different order or on a second page. Complete-menu and identical-open comparison

On another 16 public files, two models answered fresh questions using the compact reader, the detailed reader and a single reply with passages and nearby text. The one-reply reader gave 26 fully supported answers across 32 model/question pairs, the detailed reader gave 21 and the compact reader gave 20. The compact reader took fewer visible tokens than the detailed reader on both models. Provider input and elapsed time varied by model. [Paired results, original-source checks and full retry costs](../../../records/library-transfer-20261206/mixed-production.md#did-the-compact-tools-improve-answers)

## Run the source-integrity tests

```sh
.venv/bin/python -m pytest -q \
  demo/library_transfer/linked_tables/test_html_ingest.py \
  demo/library_transfer/linked_tables/test_html_service.py \
  demo/library_transfer/linked_tables/test_html_mixed.py \
  demo/library_transfer/linked_tables/test_html_production.py \
  demo/library_transfer/linked_tables/test_html_flexible.py \
  demo/library_transfer/capabilities
```

The tests cover duplicate anchors and filenames, local relative links and fragments, column and row spans, missing headers, nested tables, mixed prose, Unicode byte positions, source edits, restricted file lists, failed lookups, short-handle expiry, and real stdio communication with the local dense model.
