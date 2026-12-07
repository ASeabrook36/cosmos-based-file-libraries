# Default citation trial

[Results and worked examples](../../docs/default-table-citations-20261206.md)

This trial runs the ordinary local file-library question command, captures its real MCP traffic, and evaluates two ways to open the same answer's citations. The paired comparison uses the same original model answer and calls. The opt-out comparison makes six separately sampled model calls as a check on timing variability. [Trial protocol](protocol.md) · [Held-out files, sources and questions](fixture/provenance.json) · [Separate all-prose check](prose_check/README.md)

Ask a new question from the repository root. This uses the Codex subscription and writes a local trace. The path printed after the answer opens the verified sources when the answer has eligible citations. Add `--literal-citations` to compare ordinary line references.

```sh
.venv/bin/python scripts/ask_file_library.py \
  --corpus demo/default_citation_trial/fixture/originals \
  --folder /tmp/gtfs-local-answer \
  "In the example stop times, when does CITY1 arrive at and depart NADAV?"
```

[Replay the graded main experiment](replay.md) for both models without making any model calls. These additional local checks verify the independently audited source lines, the all-prose answers, and the warm 10–500 document timing experiment.

```sh
.venv/bin/python demo/default_citation_trial/audit_support.py --verify
.venv/bin/python demo/default_citation_trial/prose_check/prepare.py --verify
.venv/bin/python demo/default_citation_trial/prose_check/run.py --tier luna --verify
.venv/bin/python demo/default_citation_trial/prose_check/run.py --tier sol --verify
.venv/bin/python demo/default_citation_trial/scale_check.py --verify
```
