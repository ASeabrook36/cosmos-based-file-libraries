"""Transfer four released U1 workers to disjoint U2 grade receipts using the frozen official callback."""

import concurrent.futures
import os
import signal
import subprocess
import time
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.join import verify_stage


class PlanCaptured(Exception):
    pass


def capture(out):
    """Stop the canonical grader at its first dispatch to obtain its unmodified review callback."""
    plan = {}
    batches = study.common.batches

    def take_groups(groups, role, selected):
        plan["groups"] = groups
        plan["all"] = selected
        return batches(groups, role, selected)

    class Intercept:
        def __init__(self, **_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def map(self, fn, jobs):
            plan["callback"] = fn
            raise PlanCaptured

    with (
        patch.object(study, "ThreadPoolExecutor", Intercept),
        patch.object(study.common, "batches", take_groups),
        patch.object(study.native, "preflight", lambda: None),
    ):
        try:
            study.grades(out, True, 4)
        except PlanCaptured:
            pass
    assert "callback" in plan and plan["groups"] and plan["all"]
    return plan


def official_pid():
    ps = subprocess.check_output(["ps", "-axo", "pid=,command="], text=True)
    wanted = " -m demo.library_transfer.eval.study grade --stage current-size-u2 --workers 4"
    pids = [int(line.split()[0]) for line in ps.splitlines() if line.endswith(wanted)]
    if len(pids) > 1:
        raise RuntimeError(f"Multiple forward graders: {pids}")
    return pids[0] if pids else None


def process(out, plan, role, selected):
    ids_by_job = study.common.batches(plan["groups"], role, selected)
    jobs = [(role, ids) for ids in ids_by_job]

    def key(job):
        return f"review/r{role + 1}-{study.common.idhash(job[1])[:12]}"

    def done(job):
        return (out / "sessions" / key(job) / "receipt.json").is_file()

    def started(job):
        return (study.native.WORK / "sessions" / key(job)).exists()

    if not jobs:
        return
    # The original pool's prefix includes four live callers and slack. The tail is wholly untouched.
    prefix_end = len(jobs)
    while prefix_end > 0 and not started(jobs[prefix_end - 1]) and not done(jobs[prefix_end - 1]):
        prefix_end -= 1
    unstarted = len(jobs) - prefix_end
    count = min((len([j for j in jobs if not done(j)]) - 6) // 2, unstarted)
    if count < 2:
        print("No additional overlap-safe tail in review role", role + 1, flush=True)
        return
    cut = len(jobs) - count
    tail = jobs[cut:]
    pid = official_pid()
    if not pid:
        return
    assert all(not started(j) and not done(j) for j in tail)
    study.write_once(
        out / f"priority-review-r{role + 1}.json",
        dict(
            sourceFreeze=study.filehash(out / "freeze.json"),
            answersSHA256=study.filehash(out / "answers.json"),
            guard=study.native.live.USAGE_CEILING,
            workers=4,
            forwardWorkers=4,
            forwardPid=pid,
            canonicalRole=role + 1,
            jobIDs=[key(j) for j in tail],
            heldPrefixMargin=6,
            method="The unchanged frozen grader callback replays these originally scheduled, disjoint tail jobs.",
        ),
    )
    print("Reserved", len(tail), "canonical disjoint grade batches for role", role + 1, flush=True)
    study.native.preflight()
    stopped = False
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            pending = {pool.submit(plan["callback"], j) for j in tail}
            while pending:
                if not stopped and sum(not done(j) for j in jobs[:cut]) <= 6:
                    assert official_pid() == pid
                    os.kill(pid, signal.SIGSTOP)
                    stopped = True
                finished, _ = concurrent.futures.wait(
                    pending, timeout=0.4, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for f in finished:
                    f.result()
                    pending.remove(f)
    finally:
        if stopped and official_pid() == pid:
            os.kill(pid, signal.SIGCONT)
    assert all(done(j) for j in tail)


def main():
    first = study.root_for("current-size-u1")
    second = study.root_for("current-size-u2")
    assert (study.RECORDS / "current-v1-size-study" / "named-hold.json").is_file()
    deadline = time.monotonic() + 3 * 3600
    while not (first / "reviews.json").is_file():
        if time.monotonic() > deadline:
            raise TimeoutError("U1 completion is still required")
        time.sleep(8)
    status, verified = verify_stage("current-size-u1")
    assert verified and status["status"] == "verified"
    if (second / "reviews.json").is_file():
        return
    with study.context(second, "current-size-u2"):
        plan = capture(second)
        process(second, plan, 1, plan["all"])
        # The canonical adjudication set depends on BOTH other votes. Wait without taking a native lane.
        while True:
            if (second / "reviews.json").is_file() or official_pid() is None:
                return
            votes = {}
            complete = True
            for role in (0, 1):
                for ids in study.common.batches(plan["groups"], role, plan["all"]):
                    path = second / "sessions" / f"review/r{role + 1}-{study.common.idhash(ids)[:12]}" / "receipt.json"
                    if not path.exists():
                        complete = False
                        break
                    for case in study.read(path)["decision"]["cases"]:
                        votes.setdefault(case["caseId"], []).append(study.common.flags(case))
                if not complete:
                    break
            if complete:
                assert all(len(v) == 2 for v in votes.values()) and votes.keys() == plan["all"]
                disputed = {key for key, values in votes.items() if values[0] != values[1]}
                process(second, plan, 2, disputed)
                return
            if time.monotonic() > deadline:
                raise TimeoutError("U2 canonical reviews did not finish")
            time.sleep(3)


if __name__ == "__main__":
    main()
