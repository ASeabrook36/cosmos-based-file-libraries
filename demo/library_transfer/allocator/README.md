# Compact source packets

This independent local reader uses the frozen structural ranking. It stops after ten original source units and their headings or table headers, subject to the same 900-token hard limit. A unit can be a short table row or an authored paragraph, so the actual token count follows the size of the evidence. The cap of ten was chosen using historical data.

The renderer groups excerpts of the same file in original line order. The first range prints the full relative file path. Later ranges inherit that file until the next named file. Contiguous ranges are merged only when there is no omitted non-whitespace content between them. Every individual source slice keeps the same canonical filename, line and character offsets, file digest, and text. The renderer uses the original display when it is shorter. Models should cite the full filename and original line numbers when giving an answer.

    .venv/bin/python -m demo.library_transfer.allocator --corpus ./library --questions ./questions.json --budget 900 --cache /tmp/reader-cache.sqlite --output ./compact.json --matched-controls

The output contains a compact arm and, optionally, original flat, nearby, and structural controls individually capped at the compact arm's actual rendered token count for each question. The underlying reader has a minimum API budget of 48 tokens. The standard 900-token controls come from the existing frozen reader CLI. In Python use CompactReader(engine).packet(question, budget=900, document=None). No additional index or model calls are needed.

## Historical calibration

The five earlier panels held 82 questions. An answer's evidence counted as complete only when each required quote was present at its original source coordinates. These numbers describe evidence availability before an answering model reads it.

| Reader | Complete | Mean evidence tokens |
| --- | ---: | ---: |
| Flat, 900 ceiling | 66 | 888 |
| Nearby, 900 ceiling | 62 | 887 |
| Structure, 900 ceiling | 75 | 887 |
| Structure, same 900-token selection with compact location labels | 75 | 796 |
| Structure, ten units and original labels | 75 | 715 |
| Structure, ten units and compact location labels | 75 | 650 |
| Flat, capped per question to the ten-unit packet's actual length | 62 | 638 |
| Nearby, same per-question cap | 56 | 638 |
| Structure, same per-question cap | 73 | 636 |

Eight units produced 74 complete cases at 587 tokens before compacting locations. Ten was the smallest of the tested values (4, 6, 8, 10, 12, 16) that preserved all 75 cases. Applying compact location labels to the same flat or nearby slices saved fewer than four tokens per question on average. Directly retrieved windows already have few separate source labels.

A discarded design added an independent raw-unit index, split compound questions, reranked for novelty, and supplied a small corroborating passage. With a 630-token cap it recovered 71 complete cases, versus 72 with the existing structural ranking. It also cost an additional 8 ms in that historical replay.

To reproduce the packet and token-matched rows from the table, run the historical harness with the encoder configured as in the reader README.

    .venv/bin/python -m demo.library_transfer.allocator.history --cache /tmp/reader-cache.sqlite --output /tmp/reader-history.json

Runtime fields for the label-only controls are inherited from their original source retrieval. For new accuracy or response-time claims, test actual answers on unfamiliar libraries and include full model time and billed tokens.
