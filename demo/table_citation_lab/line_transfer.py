"""Prospective validation of passive citations on the larger holdout and grading of its active comparators."""

import argparse
import gzip
import importlib.util
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import line_open_review
import review
import trial

from demo.row_header_trial import grade as engine
from demo.table_citation_lab.autolink import run as upstream
from fli_demo.tabular_library_mcp import TabularServer

LAB = trial.HERE
ROOT = trial.ROOT
DEST = trial.OUT / "line-transfer"
WORK = trial.WORK / "line-transfer"


def seal():
    files = [
        Path(__file__),
        LAB / "autolink" / "fixture" / "lock.json",
        LAB / "line_open_protocol.md",
        ROOT / "src/fli_demo/table_line_open.py",
        Path(trial.__file__),
        Path(line_open_review.__file__),
    ]
    return upstream.checked_file(
        DEST / "method.json",
        {
            "hashes": {str(p.relative_to(ROOT)): trial.sha(p.read_bytes()) for p in files},
            "models": trial.MODELS,
            "opening": "original question",
            "followups": trial.MAX_FOLLOW,
            "grading": "two masked assessments of identical answers, third assessment on disagreement",
            "scope": "All 20 locked questions. No chance to request a new search after post-answer binding.",
        },
    )


def jobs(tier):
    return [{**r, "arm": "current"} for r in upstream.schedule(tier) if r["arm"] == "compact"]


@contextmanager
def server_for(family, arm):
    assert arm == "current"
    server = TabularServer(upstream.FIXTURE / family / "originals")
    try:
        yield server
    finally:
        server.library.db.close()
        if server.grid:
            server.grid.db.close()


def run(tier, verify):
    spec = importlib.util.spec_from_file_location("line_transfer_trial", trial.__file__)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    harness.OUT, harness.WORK = DEST, WORK
    harness.seal, harness.schedule, harness.server_for = seal, jobs, server_for
    harness.run(tier, replay=verify)


def grade(series, options):
    # The same two graders, held-out facts and unchanged source resolver are used in each study.
    trial.HERE = upstream.HERE
    if series == "passive":
        trial.OUT = DEST
        cases, groups, lookup, openings = line_open_review.build("fresh")
        target = DEST
        if "--run" in options:
            trial.save(DEST / "openings.json", openings)
    else:
        target = upstream.OUT
        traces = {
            tier: json.loads(gzip.decompress((target / tier / "traces.json.gz").read_bytes())) for tier in trial.MODELS
        }
        cases, groups, lookup = review.cases_from(traces)
    engine.load_cases = lambda: (cases, groups, lookup)
    engine.RULES = review.RULES
    engine.RECORD = target
    engine.run_answers.ARMS = sorted({k[2] for k in lookup})
    sys.argv = [sys.argv[0], *options, "--work", str(WORK / ("review-" + series))]
    engine.main()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(add_help=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tier", choices=trial.MODELS)
    mode.add_argument("--grade", choices=("passive", "active"))
    cli.add_argument("--verify", action="store_true")
    args, other = cli.parse_known_args()
    if args.tier:
        run(args.tier, args.verify)
    else:
        grade(args.grade, other)
