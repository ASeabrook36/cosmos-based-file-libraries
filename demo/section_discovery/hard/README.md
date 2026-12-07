# Answering from competing rules

The main library contains fifteen original fictional documents about island parcel transport, archive loans and rehearsal rooms. Each collection includes plausible but inapplicable rules. The controlling date can be the booking, request, return or event date. Some questions ask for a fact that the library never supplies.

## Try the working MCP

From the repository root, run the following command to ask a question through the native Codex MCP client. It uses a ChatGPT-authenticated Codex session and a local index.

```sh
.venv/bin/python -m scripts.ask_section_library \
  --corpus demo/section_discovery/hard/corpus --arm headings \
  "Two late cases arrive at Silt on 20 August 2028, booked on 13 and 14 August. Neither has a special enclosure. Which movement applies to each, and which date controls?"
```

Use `--arm passage_only` for the measured search-only server, or `--arm passages` for passage search with original section reads. The `headings` setup adds searchable heading paths. For source-bound descriptions, use `--arm descriptions --descriptions demo/section_discovery/hard/descriptions.json`. The `global_evidence` and `linked_evidence` setups also attach up to two extra original passages to each section-search result. The latter follows printed references into other documents, then fills unused slots by ordinary passage ranking. The `anchored_evidence` setup keeps the highest-ranked extra global passage and can follow one topically relevant reference. Pass `--trace /tmp/section-answer.json` to capture the native client's tool calls and answer. The evaluation harness fixes the openings and follow-up budget so the measurements can be paired.

Inspect a linked search without using model quota. The output identifies the original passage that supplied each cross-reference and the source returned through it.

```sh
.venv/bin/python -m fli_demo.section_links_mcp \
  --corpus demo/section_discovery/hard/corpus --arm linked_evidence \
  --explain "Silt public pier closure numbered chit signature movement"
```

## Reproduce the experiment

The [protocol](evaluation/protocol.md) defines both cohorts and their budgets. The [sensitivity check](evaluation/qualification.md) describes the independent answer-key audit. The main [source manifest](evaluation/manifest.json), [questions](evaluation/questions.json) and [rubric](evaluation/gold.json) are frozen together. Each source quote carries a file and line range. The answerer receives only its question and the results of its library calls.

Choose a fresh private directory outside the repository. Generate descriptions into that directory, then run the main comparison. Generating and scoring fresh answers uses Codex quota.

```sh
work=$(mktemp -d)
.venv/bin/python -m scripts.section_discovery_descriptions \
  --corpus demo/section_discovery/hard/corpus --work "$work/descriptions" \
  --output "$work/descriptions.json"
.venv/bin/python demo/section_discovery/evaluation/run_hard.py all \
  --work "$work/main-run" --descriptions "$work/descriptions.json" \
  --generation-receipt "$work/descriptions/generation.json" --output "$work/main-scorecard.json"
```

Use a new directory for a new run. Rerunning in the same directory resumes completed calls only when their exact inputs match.

The [results for the study](../../../docs/hard-section-accuracy-20261203.md) link to offline replays of every answer. The [passage-only supplement](evaluation/passage-only-protocol.md), [transfer test](evaluation/transfer-protocol.md) and [long-section test](evaluation/long-section-protocol.md) describe their additional controls. The `reserve`, `transfer` and `long` directories contain the three independent source and question sets.

The verification command below replays the published tool responses locally without model calls. The original prompts, incoming evidence and provider receipts are also retained in the private study archive.

```sh
.venv/bin/python demo/section_discovery/evaluation/verify_hard_replay.py \
  --scorecard records/local-hard-section-accuracy-20261203.json \
  --corpus demo/section_discovery/hard/corpus \
  --descriptions demo/section_discovery/hard/descriptions.json \
  --check records/local-hard-section-accuracy-replay-20261203.json
```
