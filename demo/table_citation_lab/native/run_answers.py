"""Run or replay the native panel using the existing subscription and quota-guarded launcher."""

import argparse
from pathlib import Path

from demo.row_header_trial import run_answers as trial
from demo.table_citation_lab.native.prepare import RECORD


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tier", choices=(*trial.MODELS, "both"))
    cli.add_argument("--verify", action="store_true")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--sparse", action="store_true")
    mode.add_argument("--groups", action="store_true")
    opt = cli.parse_args()
    trial.RECORDS = RECORD
    trial.WORK = Path("/private/tmp/fli-native-citation-answers-20261206")
    if opt.sparse:
        trial.RECORDS /= "sparse"
        trial.WORK = trial.WORK.with_name(trial.WORK.name + "-sparse")
        trial.ARMS = ("dense", "sparse")
    if opt.groups:
        trial.RECORDS /= "groups"
        trial.WORK = trial.WORK.with_name(trial.WORK.name + "-groups")
        trial.ARMS = ("individual", "set")
    for tier in trial.MODELS if opt.tier == "both" else [opt.tier]:
        trial.run(tier, opt.verify)


if __name__ == "__main__":
    main()
