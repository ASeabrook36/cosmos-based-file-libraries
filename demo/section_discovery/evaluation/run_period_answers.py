"""Run the predeclared, account-gated local theatre worksheet answer trial."""

import argparse
import itertools
import json
import random
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import run_packet_views
from run_native_cell_receipts import install_gate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STUDY = ROOT / "demo/source_context/period_transfer"
END = datetime.fromisoformat("2026-12-03T22:47:00+00:00")
ARMS = ("plain", "dated_cells", "precise_dates")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "all", "publish", "replay"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--quota-state", type=Path, required=True)
    a = p.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    q = json.loads((STUDY / "evaluation/questions.json").read_bytes())
    jobs = list(itertools.product(sorted(r["id"] for r in q), ARMS, [1]))
    random.Random(1430).shuffle(jobs)
    schedule = a.work / "scheduled-jobs.json"
    if a.stage == "freeze" and not schedule.exists():
        schedule.write_text(json.dumps(jobs, indent=2) + "\n")
    assert json.loads(schedule.read_bytes()) == [list(j) for j in jobs]
    if a.stage == "all":
        install_gate(SimpleNamespace(work=a.work, quota_state=a.quota_state, until=END))
    sys.argv = [
        str(HERE / "run_packet_views.py"),
        a.stage,
        "--study",
        str(STUDY),
        "--name",
        "period-answers",
        "--work",
        str(a.work),
        "--quota-state",
        str(a.quota_state),
        "--protocol",
        str(STUDY / "answer-protocol.md"),
        "--until",
        END.isoformat(),
        "--output",
        str(ROOT / "records/local-context-period-answers-20261203.json"),
        "--model",
        "gpt-6-luna",
        "--models",
        "gpt-6-luna",
        "--workers",
        "12",
        "--repeats",
        "1",
    ]
    for mode in ARMS:
        sys.argv += ["--method", mode, "fli_demo.period_packet_mcp", mode]
    for path in [
        Path(__file__).resolve(),
        STUDY / "build_answers.py",
        HERE / "worksheet_quota_gate.py",
        HERE / "run_native_cell_receipts.py",
        ROOT / "src/fli_demo/dated_worksheet_mcp.py",
        ROOT / "src/fli_demo/precise_worksheet_dates_mcp.py",
        ROOT / "src/fli_demo/worksheet_grid_mcp.py",
        STUDY / "questions.json",
        STUDY / "attendance.xlsx",
    ]:
        sys.argv += ["--seal-extra", str(path)]
    run_packet_views.main()


if __name__ == "__main__":
    main()
