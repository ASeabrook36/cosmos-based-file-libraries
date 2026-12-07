"""Replay the registered extension's original alias-aware answer runner, always offline."""

import argparse

from demo.library_transfer.eval import append_study, study

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("raw-u1", "raw-u2"))
    stage = parser.parse_args().stage
    with study.context(study.root_for(stage), stage):
        append_study.answers(stage, False, 4)
