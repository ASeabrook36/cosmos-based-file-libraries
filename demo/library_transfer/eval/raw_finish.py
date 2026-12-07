"""Run and independently replay one raw-control transfer stage through its blind reviews."""

import argparse
import subprocess
import sys

from . import study
from .compact_finish import command, wait_for
from .raw_prepare import PANELS


def finish(panel, workers, after):
    if after:
        wait_for(study.root_for(after) / "compact-comparison.json")
    stage = "raw-" + panel
    wait_for(study.root_for(panel) / "answers.json")
    command("answer", stage, workers)
    command("verify-answers", stage, 4)
    wait_for(study.root_for(panel) / "reviews.json")
    command("grade", stage, workers)
    command("verify-grades", stage, 4)
    subprocess.run([sys.executable, "-m", "demo.library_transfer.eval.raw_outcomes", panel, "--graded"], check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    p.add_argument("--workers", type=int, default=6, choices=range(1, 9))
    p.add_argument("--after", choices=("compact-primary", "compact-external-a"))
    args = p.parse_args()
    finish(args.panel, args.workers, args.after)
