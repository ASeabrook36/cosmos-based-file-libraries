# Search sections and read the original evidence

The [hard accuracy follow-up](hard/README.md) includes four unfamiliar libraries with competing rules, a literal passage-search control, cross-document reference experiments and a separate long-section test. [Results and interactive replays](../../docs/hard-section-accuracy-20261203.md)

This local demo lets an assistant search across twelve Git manuals, find a section by its subject, and read the source with file and line citations. It runs over a frozen Git 2.53.0 collection. You can inspect the evidence in a terminal or ask a question through a real MCP client. For a short walkthrough, start with the [fictional procurement example](example-policy/README.md) or explore the recorded trials offline.

Run the commands below from the repository root, in the project's existing virtual environment. For a new checkout, the project's local setup command is `sh scripts/dev setup`.

## Try it without a model

```sh
.venv/bin/python -m fli_demo.section_mcp --arm descriptions --interactive
```

Enter `s worktree lock reason` to list section candidates. Enter `r 1` to open the first one, or `p portable device locked worktree` to search for original passages. The inspector prints document and line ranges. This path runs entirely on the local machine.

## Ask Codex through MCP

```sh
.venv/bin/python -m scripts.ask_section_library \
  "How can I give a linked working tree a reason for being locked, and where can I see it?"
```

This path uses an installed Codex CLI signed in with ChatGPT. It starts a fresh session with the local MCP server, prints the tool calls and answer, and checks that cited line ranges were delivered. Add `--trace /path/to/trace.json` to save the actual calls, sources and answer. The default uses authored headings. Add `--arm passages` for passage-only search, `--arm descriptions` for searchable descriptions, or `--arm section_passages` for original passages attached to the suggested sections. The natural-language client uses Codex quota. All three configurations use local retrieval and zero Azure services.

## Connect another MCP client

Configure a stdio server with the absolute path to this checkout's `.venv/bin/python` as its executable. Its arguments, in order, are `-m`, `fli_demo.section_mcp`, `--arm`, `descriptions`, `--corpus`, the absolute path to `demo/section_discovery/corpus`, `--descriptions`, and the absolute path to `demo/section_discovery/descriptions.json`. The server supports MCP protocol version `2025-06-18`.

| Tool | What it gives the assistant |
| --- | --- |
| `search_passages(query)` | Up to three passages from any document, each with original text, line range and a versioned section reference. |
| `find_sections(query)` | Up to three original heading paths and section references. In the descriptions configuration, candidates include a generated description. |
| `read_source(reference, start_line?)` | Original lines from the selected section, a citation and a continuation for long sections. |

The passage configuration exposes passage search and source reads. The headings configuration adds a separately searchable index of heading paths. The descriptions configuration indexes and displays a short source-bound description alongside each heading. A search result is a place to look. The assistant can use the original passage or source read as evidence.

## How the representation maps to Cosmos

The prototype builds separate SQLite FTS5 indexes for passages and section candidates at startup. It uses BM25 lexical ranking, with the same passage index and read logic in every configuration. The frozen collection has 246 passage records and 130 section records. Each section links its filename, original-byte SHA-256 and node ID to a precise source range. Changing a document invalidates its old handle and description. The source structure comes from the project's Markdown parser.

In the proposed Cosmos implementation, the section candidate carries the library/document partition keys, source revision, heading path, retrieval text, node ID and a reference to the canonical artifact. Passage candidates continue to point to original text. An authorized reader resolves the selected version in stored source. A section record could be co-located with passage records or live in a separate index. This local pilot measures the utility of those records and tools. Physical Cosmos placement, vector ranking, RU, and Azure deployment latency require separate measurements.

The frozen comparison uses `descriptions.json`. The live Codex client uses `descriptions-reviewed.json` in the configurations that need descriptions. It includes two original-source wording corrections. To generate descriptions for a different Markdown corpus using ChatGPT quota, run `.venv/bin/python -m scripts.section_discovery_descriptions --help`. The generator accepts only a ChatGPT login and records source hashes, model usage and a restartable private receipt for each file.

## Reproduce the pilot

The [frozen protocol](evaluation/protocol.md) defines the questions, control conditions, source-only diagnostic and scoring. The [corpus provenance](provenance/README.md) includes the original manual sources, license and fidelity checks. Inspect the source mappings without a model using the command documented there. The [results](../../docs/local-section-discovery-pilot-20261203.md) explain how the three interfaces performed.

Replaying the model experiment consumes Codex quota. For a new run, choose a new private work directory. The evaluator freezes its inputs before answering. Keep the question author, description generator and retrieval developer separate when using new documents or questions.

```sh
.venv/bin/python demo/section_discovery/evaluation/run_pilot.py freeze --work /tmp/fli-new-pilot
.venv/bin/python demo/section_discovery/evaluation/run_pilot.py all --work /tmp/fli-new-pilot
```

To publish the new run's scorecard and rebuild an offline comparison, use the tools below. The checked-in HTML uses the primary study's frozen passages, labels and scores.

```sh
.venv/bin/python demo/section_discovery/evaluation/score_pilot.py --work /tmp/fli-new-pilot --output /tmp/fli-new-scorecard.json
.venv/bin/python demo/section_discovery/evaluation/build_replay.py --help
```

The [eight-question follow-up](evaluation/followup-protocol.md) compared hints alone, two extra global passages, and up to two original passages selected through the suggested sections. Its stdio entry point is `python -m fli_demo.section_evidence_mcp`. Its configurations are `hints`, `extra_passages`, and `section_passages`. The source slots and tool budgets are matched across the two source-returning configurations. All three use the reviewed descriptions. The [reserve questions and grading references](evaluation/reserve/manifest.json) were released after evaluation.
