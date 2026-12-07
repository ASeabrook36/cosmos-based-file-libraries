"""Prewarm disjoint tail groups using canonical prompts, preserving in-flight forward study workers."""

import argparse
import concurrent.futures
import os
import signal
import time

from demo.library_transfer.eval import study


def run(label, forward_pid, final_prefix=False):
    stage = "current-size-" + label
    out = study.root_for(stage)
    design, packets = study.verify_seal(out)
    assert stage in {"current-size-u1", "current-size-u2"} and design["reusedStage"] is None
    schedule = design["schedule"]

    def path(job, arm):
        return f"answer/{job['tier']}/{job['id']}-{arm}"

    def done(job):
        return all((out / "sessions" / path(job, a) / "receipt.json").is_file() for a in job["arms"])

    missing = [i for i, j in enumerate(schedule) if not done(j)]
    # Leave a substantial incomplete prefix to the active workers, and reserve the later, disjoint half.
    if final_prefix:
        previous = study.read(out / "tail-prewarm.json")
        end = previous["fixedTailStart"]
        until = time.monotonic() + 1800
        while not all(done(j) for j in schedule[end:]):
            if time.monotonic() > until:
                raise TimeoutError("Earlier tail reservation has not finished")
            time.sleep(3)
        missing = [i for i in range(end) if not done(schedule[i])]
        if len(missing) < 6:
            print("The remaining prefix already fits its active dispatchers.", flush=True)
            return
        cut = end - min(len(missing) // 2, len(missing) - 4)
        margin = 2
    else:
        end = len(schedule)
        cut = end - max(0, (len(missing) - 8) // 2)
        margin = 8
    tail = schedule[cut:end]
    assert len(tail) >= 2 and all(not done(j) for j in tail)
    private = study.native.WORK
    for j in tail:
        for a in j["arms"]:
            assert not (private / "sessions" / path(j, a)).exists(), "Tail already active."
    study.write_once(
        out / ("prefix-prewarm.json" if final_prefix else "tail-prewarm.json"),
        dict(
            workers=2,
            forwardProcesses=forward_pid,
            partialAtStart=sum(done(j) for j in schedule),
            fixedTailStart=cut,
            groups=[{"id": j["id"], "tier": j["tier"], "arms": j["arms"]} for j in tail],
            sourceSeal=study.filehash(out / "freeze.json"),
            overlapProtection=(
                f"Hold the forward study parent when {margin} preceding groups remain. "
                "Resume after the reserved tail finishes."
            ),
        ),
    )

    def issue(j):
        contents = packets[j["id"]]
        for a in j["arms"]:
            prompt = study.native.prompt(contents["question"], contents[a]["text"])
            study.native.session(path(j, a), prompt, study.native.live.FINAL, study.native.MODELS[j["tier"]], True)
        return j["id"], j["tier"]

    study.native.preflight()
    stopped = False
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {pool.submit(issue, j) for j in tail}
            while jobs:
                if not stopped and sum(not done(j) for j in schedule[:cut]) <= margin:
                    os.kill(forward_pid, signal.SIGSTOP)
                    stopped = True
                    print("Held forward dispatcher at safe distance. In-flight external children continue.", flush=True)
                completed, _ = concurrent.futures.wait(
                    jobs, timeout=0.5, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for f in completed:
                    jobs.remove(f)
                    print("Prewarmed", *f.result(), flush=True)
    finally:
        if stopped:
            os.kill(forward_pid, signal.SIGCONT)
            print("Resumed canonical forward dispatcher.", flush=True)
    assert all(done(j) for j in tail)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=["u1", "u2"])
    cli.add_argument("forward_pid", type=int)
    cli.add_argument("--final-prefix", action="store_true")
    a = cli.parse_args()
    stage = "current-size-" + a.panel
    with study.context(study.root_for(stage), stage):
        run(a.panel, a.forward_pid, a.final_prefix)
