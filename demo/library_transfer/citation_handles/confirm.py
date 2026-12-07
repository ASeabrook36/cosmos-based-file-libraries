"""Finish and replay the prospectively sealed ordinary-passage citation controls on two mixed libraries."""

import argparse
import sys
from unittest.mock import patch

from demo.library_transfer.eval import review_completeness, study

from . import trial

STAGES = ("handles-primary-ordinary", "handles-c-ordinary")


def run(stage, workers):
    out = study.root_for(stage)
    design, _ = study.verify_seal(out)
    parent = study.root_for(design["reusedStage"])
    assert (parent / "answers.json").is_file() and (parent / "reviews.json").is_file()
    assert study.native.live.USAGE_CEILING == 90
    for action in ("answer", "verify-answers", "grade", "verify-grades"):
        if (
            action in ("answer", "grade")
            and (out / ("answers.json" if action == "answer" else "reviews.json")).exists()
        ):
            continue
        with (
            review_completeness.validate_batches(out),
            patch.object(sys, "argv", ["trial", action, "--stage", stage, "--workers", str(workers)]),
        ):
            trial.main()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=STAGES)
    cli.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    args = cli.parse_args()
    run(args.stage, args.workers)
