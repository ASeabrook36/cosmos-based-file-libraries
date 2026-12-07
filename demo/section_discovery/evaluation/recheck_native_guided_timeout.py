"""Repeat only native provider timeouts that delivered no source or answer, preserving their original failures."""

import argparse
from datetime import datetime
from pathlib import Path

from quota_cli import check_login, digest, load, save
from run_native_guided_depth import acquire, binding, grade, measure, study_cases
from run_pilot import REPO


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["libraries", "original-work", "work", "quota-state", "output"]:
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--until", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    if args.original_work.resolve() == args.work.resolve() or args.work.resolve().is_relative_to(REPO):
        parser.error("Use an independent private retry folder")
    frozen = binding(args)
    assert load(args.original_work / "freeze.json") == frozen
    data = study_cases(args, frozen)
    jobs = []
    originals = []
    for f in sorted(args.original_work.glob("sessions/*/*/*/trace.json")):
        trace = load(f)
        if trace["exitCode"] != 124 or trace["calls"] or trace["answer"] or trace["usage"]:
            continue
        q = f.parent.name
        jobs.append((q, trace["model"], trace["config"]))
        assert trace["question"] == data[q][2]["question"]
        assert trace["eventsSHA256"] == digest((f.parent / "events.jsonl").read_bytes())
        originals.append(
            {
                k: trace[k]
                for k in ["question", "config", "model", "exitCode", "eventsSHA256", "elapsedSeconds", "usage"]
            }
        )
    assert len(list(args.original_work.glob("sessions/*/*/*/trace.json"))) == 64
    if not 0 < len(jobs) <= 2:
        parser.error("This sensitivity supports one or two no-evidence timeouts")
    check_login()
    trials = []
    for job in jobs:
        acquire(args, data, job)
        grade(args, data, job)
        trials.append(measure(args, data, job))
    save(
        args.output,
        {
            "freeze": frozen,
            "scope": (
                "One supplementary attempt for each 300-second provider/client timeout that emitted zero calls, "
                "answer or usage receipt. All original trial outcomes remain in the primary scorecard."
            ),
            "originalNoEvidenceTimeouts": originals,
            "trials": trials,
            "azureSpendUSD": 0,
        },
    )
    print([(t["id"], t["model"], t["config"], t["pass"]) for t in trials])


if __name__ == "__main__":
    main()
