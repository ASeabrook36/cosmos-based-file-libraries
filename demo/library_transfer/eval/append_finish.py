"""Run a source-preserving paired study after the preceding passage-control trials release their slots."""

import argparse
import subprocess
import sys

from . import study
from .append_prepare import PANELS, PARENT
from .compact_finish import wait_for


def run(panel, workers):
    stage = "append-" + panel
    prior = "raw-unscoped" if panel == "unscoped" else "raw-external-b-scoped"
    wait_for(study.root_for(prior) / "raw-comparison.json")
    wait_for(study.root_for(PARENT[panel]) / "answers.json")
    for action in ("answer", "verify-answers", "grade", "verify-grades"):
        if action == "grade":
            wait_for(study.root_for(PARENT[panel]) / "reviews.json")
        print(stage, action, flush=True)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "demo.library_transfer.eval.append_study",
                action,
                "--stage",
                stage,
                "--workers",
                str(workers if not action.startswith("verify") else 4),
            ],
            check=True,
        )
    subprocess.run([sys.executable, "-m", "demo.library_transfer.eval.append_outcomes", panel, "--graded"], check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    p.add_argument("--workers", type=int, default=6, choices=range(1, 9))
    a = p.parse_args()
    run(a.panel, a.workers)
