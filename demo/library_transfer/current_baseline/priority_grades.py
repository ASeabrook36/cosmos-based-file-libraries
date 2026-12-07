"""Preserve active answer children and allocate four blinded grade lanes per standalone panel."""

import argparse
import concurrent.futures
import os
import signal
import subprocess
import sys
import time

from demo.library_transfer.eval import study


def command(pid):
    return subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout.strip()


def finish(label):
    stage = "current-size-" + label
    out = study.root_for(stage)
    deadline = time.monotonic() + 3 * 3600
    while not (out / "answers.json").is_file():
        if time.monotonic() > deadline:
            raise TimeoutError(stage)
        children = subprocess.run(
            ["ps", "-axo", "command="], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        if not any(
            "demo.library_transfer.eval.study answer --stage " + stage + " --workers" in row for row in children
        ):
            raise RuntimeError("Forward answer process exited without its verified aggregate for " + stage)
        time.sleep(10)
    for action in ["verify-answers", "grade", "verify-grades"]:
        subprocess.run(
            [sys.executable, "-m", "demo.library_transfer.eval.study", action, "--stage", stage, "--workers", "4"],
            cwd=study.ROOT,
            check=True,
        )
    return stage


def main(pid):
    assert command(pid).endswith(" -m demo.library_transfer.current_baseline.size_queue"), command(pid)
    ensures = [study.root_for("current-size-" + panel) for panel in ["u1", "u2"]]
    assert all(not (out / "answers.json").exists() and not (out / "sessions" / "review").exists() for out in ensures)
    # Its current 2+2 forward answer children and the separate 2+2 tail helpers remain runnable.
    # The existing coordinator will reverify both finished stages before launching either named stage.
    os.kill(pid, signal.SIGSTOP)
    print("Held canonical coordinator only; its current answer children continue.", flush=True)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for future in concurrent.futures.as_completed([pool.submit(finish, panel) for panel in ("u1", "u2")]):
                print("Verified priority standalone grades", future.result(), flush=True)
    finally:
        if (study.RECORDS / "current-v1-size-study" / "named-hold.json").exists():
            print("The named-file queue remains held at the administrator's request.", flush=True)
        elif command(pid).endswith(" -m demo.library_transfer.current_baseline.size_queue"):
            os.kill(pid, signal.SIGCONT)
            print("Canonical coordinator resumed.", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("coordinator", type=int)
    main(p.parse_args().coordinator)
