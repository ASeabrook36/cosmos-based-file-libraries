# World Cube Association historical rulebook test

The library contains the official English WCA Regulations and Guidelines for August 2023, January 2024 and January 2025. The publisher prints each document's title on line 1 and its edition on line 3. All six documents keep their exact release bytes under opaque basenames. A case about a historic edition names that edition directly. The cohort supplies no separate change register. [Official release history](https://github.com/thewca/wca-regulations/releases)

| Edition | Publisher release | Immutable commit |
| --- | --- | --- |
| August 1, 2023 | [August 2023](https://github.com/thewca/wca-regulations/releases/tag/official-2023-08-01) | [d9154b8](https://github.com/thewca/wca-regulations/tree/d9154b8c4ddd3fff82dff7c750989569b55f8dfe) |
| January 1, 2024 | [January 2024](https://github.com/thewca/wca-regulations/releases/tag/official-2024-01-01) | [e3964c4](https://github.com/thewca/wca-regulations/tree/e3964c4ac009abff19ca055ea0c113049747f52b) |
| January 1, 2025 | [January 2025](https://github.com/thewca/wca-regulations/releases/tag/official-2025-01-01-fixed) | [7d7a27d](https://github.com/thewca/wca-regulations/tree/7d7a27dd1b878853bed4f9b89aa34bd8a443dfde) |

The source manifest records each original filename, publisher URL, full commit, SHA-256, edition, byte count and line count. A publisher source link with a GitHub `#L12-L14` suffix opens the corresponding original lines. These release roots contained no license file. The repository copy of this study consists of original study materials, checksums and source coordinates. The materializer fetches the rulebook texts directly from the publisher and builds the quoted answer key locally. [Six-file provenance manifest](sources.json)

## Reproduce the library

From the repository root, choose a private working directory. The following command downloads the six documents by immutable commit, verifies SHA-256 and reconstitutes the exact evaluation inputs. Add `--from-local DIR` to reuse existing verified files under their opaque basenames.

```sh
wca_study=$(mktemp -d)
.venv/bin/python demo/source_context/public_rulebooks/materialize.py --dataset "$wca_study"
```

The resulting directory contains `corpus/*.md` plus `evaluation/questions.json`, `evaluation/gold.json` and `evaluation/manifest.json`. The materializer verifies the exact checked-in question and full private gold digests. It rejects a source with mismatched bytes.

## How the questions were written

Four isolated ChatGPT-authenticated Codex calls received source articles on different subjects. They saw the authors' exact original lines across the three editions, with a filename and line number for every occurrence. Each proposed two changed-rule scenarios, one exception, one question requiring both a regulation and its guideline, one ordinary direct question and one genuinely unavailable local decision.

A fresh independent reviewer for each group saw the complete six-document library and the proposed questions, source references and factual keys. A second fresh reviewer evaluated any repaired cases. The sealing script keeps each initially accepted case and each repaired case that passed the second review. Every selection precedes retrieval. Source text, model prompts, full transcripts and quoted gold stay in private local receipts. The public custody record preserves each call's input, output and event digests, token usage, timing and the inclusion decision for each proposed case.

The ordinary and missing-answer controls test fact retrieval and abstention. The revision cases test whether a system can select and substantiate the requested edition when nearby versions use nearly identical wording. The questions concern this limited historical library. None asks the assistant to decide how a competition outside the supplied editions should be governed.

The authoring and source-review pipeline used `freeze_study.py` with `--phase author`, `review` and `certify` in that order. Each call used a fresh session with tools and web access disabled, and checked the included-quota guard. `seal.py` verifies those private receipts, applies the fixed inclusion rule and reconstructs the gold. Existing frozen inputs are protected against overwrite. Rebuilding the frozen library for agent tests requires the materializer alone.

The frozen set contains 21 questions and 36 required claims. Six questions concern two editions, four address exceptions, four require a rule and its guideline, four are direct controls and three ask about missing local decisions. Eight of 24 drafts needed repairs. A fresh reviewer accepted five repairs. Three cases were withheld before the first search. [Question set](questions.json) · [Selection decisions and receipts](review-receipts.json)

The shared comparison can be reproduced with `run_panel.py`. Supply one private study directory, one private work directory and scorecard, the common account quota ledger, and a timezone-aware cutoff. Use `freeze`, then `all --model gpt-6-luna` and `all --model gpt-6.2-sol`, followed by `publish` and `replay` with the same paths and deadline. The two model runs may proceed in parallel. The opening evidence audit runs without a model.

```sh
.venv/bin/python demo/source_context/public_rulebooks/evidence_audit.py --study "$wca_study" --output /tmp/wca-opening.json
```

The completed adaptive evaluation compares 336 answers across two model tiers and four readers. It reports accuracy, sourcing, reformulations, time, input tokens and the results of independently checking disputed citations. [Answer results and replay commands](results.md) · [Where complete sections could help](section-opportunity.md)
