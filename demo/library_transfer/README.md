# Source-aware library search for the library

To try one search across a workbook, a Word table, prose and verified document editions, run `.venv/bin/python -m demo.library_transfer.adaptive_mcp.replay`. Each hit offers the operations supported by its original source. [Mixed-library demo](adaptive_mcp/README.md)

The local demo takes a directory of UTF-8 Markdown or text files and exposes four read-only MCP tools over stdio. Each result is bound to the original file, line locations and SHA-256 revision. The accompanying trials measure which original evidence actually reaches an agent, whether its answer cites that evidence, and the work done up front and at query time. [Measured results and integration notes](../../docs/library-transfer-20261206.md)

For verified cross-row calculations on original spreadsheets, Word tables and Markdown, run `.venv/bin/python -m demo.library_transfer.table_mcp.replay`. The demo checks all 1,000 original worksheet rows and reopens the same receipt in a fresh MCP process. [Run the table calculation demo](table_mcp/README.md)

For edition history supplied by a file connector, run `.venv/bin/python -m demo.library_transfer.version_mcp.replay`. It distinguishes two similarly titled parts of an Act, lists their indexed dates and reopens all eight original headers in a second process. Add `--with-search` to try this alongside ordinary search. [Run the verified edition lookup](version_mcp/README.md)

## Compare two actual answers

Open the [portable side-by-side comparison](../../docs/assets/library-evidence-replay.html) in a browser to switch models, inspect the search for the star of *Hwarang*, or replay a case where following a link displaced useful evidence. These commands replay two of the earlier blinded cases. The first compares tornado tracks across two parts of a storm report. The second asks what an abbreviation means in an encyclopedia article. They show a win and a loss for grouping evidence. Add `--evidence` to see the exact source returned to each model. Replaying these cases uses no model calls.

```sh
.venv/bin/python -m demo.library_transfer.show_case --question I03
.venv/bin/python -m demo.library_transfer.show_case --stage external-a-bundle --question encyclopedia-008d33c96612
```

## Run the demo

Run these commands at the repository root with its project environment installed. On the original experiment machine the encoder and its interpreter are already configured at the defaults in the reader. Elsewhere, prepare a local model directory and a Python interpreter containing NumPy, ONNX Runtime and Hugging Face Tokenizers. The recorded encoder environment used NumPy 2.5.5, ONNX Runtime 1.32.0 and Tokenizers 0.23.3. The host project also uses tiktoken with the cl100k_base vocabulary available locally. The setup command retrieves the two public model files and verifies their digests. Subsequent reads run locally.

```sh
.venv/bin/python -m demo.library_transfer.assets --directory /path/to/minilm
export library_ENCODER_DIR=/path/to/minilm
export library_ENCODER_PYTHON=/path/to/onnx-venv/bin/python
.venv/bin/python -m demo.library_transfer.reader --corpus demo/library_transfer/fixture/corpus --arm structure --query "On May 21, which Iowa tornado had the longer track and which was wider?"
```

For use from an MCP client, launch the server as the stdio command from the repository root.

```sh
.venv/bin/python -m demo.library_transfer.service --corpus demo/library_transfer/fixture/corpus --strategy structure
```

Call `search_library` with a question. Its optional `document` argument restricts both keyword and vector ranking to a known file. Results carry source text, returned token count, and document revisions. Use `list_sections` on a returned document and revision to see section titles, source line bounds and reading costs. `read_section` opens the requested section at that same revision. For Markdown table rows, the result can include a single citation handle. Pass it to `open_table_citation` to read the original row and the explicitly declared column headers together. A file replacement invalidates old locators. Restart the snapshot to ingest the replacement. The process serves just the directory mounted for it. The prototype assumes the caller has already selected an authorized library.

Two additional local servers let the study try the reading choices under evaluation.

```sh
.venv/bin/python -m demo.library_transfer.capabilities.service --corpus demo/library_transfer/fixture/corpus
.venv/bin/python -m demo.library_transfer.direct_sections.service --corpus demo/library_transfer/fixture/corpus
```

The `capabilities.service` command takes an extracted Markdown or text library. Call `search_library` once. Each returned range supplies the operations it can perform with that original text. Call `open_evidence` with its document, revision, handle and anchor line. A row can reopen with its declared column headings, a section can reopen around a hit, and plain text offers a neighboring read. A table that exceeds the reading allowance returns the full cost required to preserve its row and headers. [Region reader](capabilities/manifest.py)

For a directory of original files, the mixed-source command chooses the local ingestion adapter and records which files provide searchable text. On a recognized multi-level worksheet, `open_worksheet_cell` reopens a physical value with its row label, complete ordered column headers and printed release context. In Word, it resolves a returned table row and header to the original table and paragraph coordinates. Plain text keeps its original line addresses. Files with readable text and unsupported higher-level structure receive ordinary text reads.

```sh
.venv/bin/python -m demo.library_transfer.capabilities.native_service --originals /path/to/your/library
.venv/bin/python -m demo.library_transfer.capabilities.replay_native
```

The second command runs a small example through the actual MCP process. On the seed inventory worksheet, cell C7 contains `1`. Its own source identifies the Harrier Cress row, the on-hand accession group, the September 3, 2024 date and the quarantined-packets column. The same library includes a Word table and a short story. Original-file replay

The `direct_sections.service` command adds `search_section_text` for a selected document and query. It ranks the full text of its headings and enclosing sections, returns original cited evidence within `max_tokens`, and gives the full cost and stable handle for each selected section. Use `open_section_text` with the same revision to continue reading. For the published scientific-paper export, pass `--qasper-paths` to use its explicit publisher-supplied heading paths. Fresh paper comparison

A separate experimental server gives the agent a list of source ranges and lets it open several together. The list can show literal previews or descriptions written at ingestion. [Run the evidence menu demo](evidence_menu/README.md)

`--strategy flat`, `nearby` and `structure` expose the three original experimental readers. `adaptive` additionally recognizes an explicit file scope or a uniquely named linked subject and uses a compact display for other questions. Validation of a strategy is specific to the test results reported for it. [Reader implementation](reader/README.md) · [Adaptive rules](adaptive/protocol.md)

To compare the extended readers, launch the same MCP command with one of these strategy values. Use the same `search_library` question and `max_tokens` for each. The default evidence limit is 900 rendered tokens.

| Strategy | Evidence returned on the first search |
| --- | --- |
| `raw425` | Passages of up to 425 tokens ranked by keyword and semantic match |
| `raw425_neighbor` | Each wide passage followed by the better-matching adjacent full passage from the same file |
| `raw_multiscale` | A mix of overlapping 125- and 425-token passages ranked using their matches at both sizes |
| `ranked_ranges` | Up to six affordable original source ranges ranked with the ingestion descriptions from `--catalogue` |
| `compact` | Up to ten ranked units from the source hierarchy, with original headers and shared file and line labels |
| `named` | Original passages from files whose unique indexed titles appear in the question, alongside conventional hits |
| `linked` | The same name lookup plus original text from a source fragment that mentions another file and relevant text from that file |

The first query for a wide-passage strategy builds its passage indexes for the selected scope. Subsequent queries reuse them. The optional `--cache /path/to/vectors.sqlite` also reuses document embeddings between server processes. [Frozen passage controls](raw_controls/README.md) · [Compact reader results](../../records/library-transfer-20261206/compact-accuracy-report.md)

To reproduce the cross-file example, start the server with `--strategy linked --corpus records/library-transfer-20261206/hotpot/B/corpus`. Search for the birth name of the star of *Hwarang: The Poet Warrior Youth*. The linked reader can return the cast from the show's article and the actor's birth name from his biography. Try `named`, `flat` and `nearby` on the same 480 files. The indexed title comes from the first top-level heading, with the file stem as a fallback for an unheaded source. A match on a title is a navigation hint. Both sides of the answer still need an original source. [Frozen named-subject algorithm](title_links/protocol.md) · [Measured calls, time and tokens](../../records/library-transfer-20261206/interactive-hotpot-b/paired-resource-costs.json)

Use `--strategy linked_when_named` for a library with a mixture of ordinary passages and linked records. This option uses linked search when the question names a unique authored title involved in a cross-file mention. Other requests use ordinary neighboring passages. An explicit file scope stays within that file. The response identifies the selected reader in `readingStrategy`. For a follow-up search, send the initial user question in `original_query` and the new search terms in `query` to preserve the original choice. Each new user question starts its own decision. [Eligibility check and scope](link_reach/protocol.md)

To see how often this feature could act on your own workload, run this local inspection on the extracted library and a sample of real questions. It reads the files, counts source headings and table rows with verified headers, and reports which questions would use linked search. It makes zero embedding or answering-model requests. The reported ceiling is the largest possible accuracy gain from the selective link feature on that sample. Raw files excluded by the text adapter are counted by extension.

    .venv/bin/python -m demo.library_transfer.link_reach.inspect_library --corpus /path/to/extracted-library --questions /path/to/questions.txt

To try the grouped evidence from the first 36-question trial, start the same server with the precomputed catalogue. The service checks that the files match the catalogue revision before accepting requests. This command runs locally. The search descriptions help choose original source ranges and stay out of the evidence returned to the agent.

```sh
.venv/bin/python -m demo.library_transfer.service --corpus demo/library_transfer/fixture/corpus --strategy bundle --catalogue records/library-transfer-20261206/catalogue-ingest
```

## Verify locally

To try the two conditional features together, start the local MCP server against the included source files.

```sh
.venv/bin/python -m demo.library_transfer.service \
  --corpus records/library-transfer-20261206/native-financial-fixture/corpus \
  --strategy source_context
```

On this snapshot, `search_library` searches the whole report, including paragraphs. Ask `search_table_rows` for `document="finance-7bbb5ae226.md"`, `max_tokens=160`, and the question “What was the percentage change in work-in-process inventory between 2018 and 2019?” It returns both year headings, the units and the selected original rows. Pass the work-in-process row's `citation` to `open_table_citation` to read its original header lines and values together. The handle belongs to that revision of the file.

On a library containing other extracted documents, this strategy also follows a unique authored title when a cross-file mention exists. For an explicitly scoped file containing only a recognized numeric table, a request of 160 tokens or less can receive the compact table view directly. A report with additional paragraphs requires an explicit table-only request. Remaining requests use ordinary passages with neighbors. The combined strategy is a local integration of separately measured features. The benchmark does not supply a representative frequency for either feature in customer traffic.

```sh
.venv/bin/python -m pytest -q demo/library_transfer/test_service.py demo/library_transfer/test_service_extended.py demo/library_transfer/reader/test_reader.py demo/library_transfer/title_links/test_names.py
.venv/bin/python -m demo.library_transfer.eval.service_parity
.venv/bin/python demo/library_transfer/eval/study.py verify-answers --stage primary
.venv/bin/python demo/library_transfer/eval/study.py verify-grades --stage primary
```

The parity command sends the original mixed-library and named-file questions through actual MCP server processes and verifies each evidence packet against the archived search. The last two commands replay the frozen local answering and grading receipts. The trial stages with live model calls use the included subscription guard and run separately from the MCP service. [Paired protocol](protocol.md) · [Experiment receipts](../../records/library-transfer-20261206)
