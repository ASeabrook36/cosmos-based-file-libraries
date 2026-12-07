# Read a passage with its governing definition or exception

[Results and limitations](../../docs/governing-passage-trial-20261206.md) · [Browse the model answers and evidence](../../docs/assets/governing-passage-comparison.html)

Run a new local search against the revised reader. This command prints the source evidence with its file and line addresses; the archived source records also preserve revision hashes. It uses no model.

```sh
PYTHONHASHSEED=0 .venv/bin/python -m demo.governing_passage_trial.reader_v2 \
  --corpus demo/governing_passage_trial/holdout_v2/corpus \
  --arm governing --query 'Where can the provider seek a confidentiality injunction under the Design Partner Agreement?'
```

Replace `governing` with `nearby` to compare an equal amount of text near the initial hits. Omit `--query` to serve `search_passages` over local stdio MCP. The public demo computes both candidate presentations to enforce equal evidence budgets. Most measured time in an answered question comes from the model.

## Replay without model calls

Run from the repository root with the project Python environment. A fixed Python hash seed reproduces a descriptive trigger label in one deterministic-reader receipt. All archived model-visible source cards were stable in the tested hash seeds.

```sh
.venv/bin/python demo/governing_passage_trial/fixture/project.py --verify
.venv/bin/python demo/governing_passage_trial/fixture/prepare_questions.py --verify
.venv/bin/python demo/governing_passage_trial/run_models.py verify
.venv/bin/python demo/governing_passage_trial/grade_models.py
.venv/bin/python demo/governing_passage_trial/audit.py --answers --verify
.venv/bin/python demo/governing_passage_trial/check_phrasing.py --verify
.venv/bin/python demo/governing_passage_trial/holdout_v2/project.py --verify
.venv/bin/python demo/governing_passage_trial/holdout_v2/prepare_questions.py --verify
PYTHONHASHSEED=0 .venv/bin/python demo/governing_passage_trial/run_v2.py verify-answers
PYTHONHASHSEED=0 .venv/bin/python demo/governing_passage_trial/run_v2.py verify-grades
.venv/bin/python demo/governing_passage_trial/audit.py --v2 --answers --verify
.venv/bin/python demo/governing_passage_trial/check_mcp.py --v2 --verify
.venv/bin/python demo/governing_passage_trial/selector/run.py verify
.venv/bin/python demo/governing_passage_trial/audit.py --selector --answers --verify
.venv/bin/python demo/governing_passage_trial/compare_costs.py --verify
```

The [first library](fixture/README.md) and [second library](holdout_v2/README.md) include original documents, projections, provenance and predeclared fact keys. [Trial records](../../records/governing-passage-trial-20261206) include the exact evidence, model receipts, blind reviews and source-level checks. The selector's budget and extra per-query model cost are described in its [protocol](selector/protocol.md).
