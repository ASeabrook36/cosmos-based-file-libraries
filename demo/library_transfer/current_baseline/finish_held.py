"""Finish offline verification after the administrator holds future named jobs, without signaling stale PIDs."""

import os
import signal
import subprocess
import time

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.join import verify_stage

from .priority_grades import command
from .review_tail import official_pid


def main():
    hold = study.read(study.RECORDS / "current-v1-size-study" / "named-hold.json")
    assert (study.root_for("current-size-u1") / "reviews.json").is_file()
    scan = subprocess.check_output(["ps", "-axo", "pid=,command="], text=True)
    pattern = f" -m demo.library_transfer.current_baseline.priority_grades {hold['originalCoordinator']}"
    matches = [int(line.split()[0]) for line in scan.splitlines() if line.endswith(pattern)]
    assert len(matches) == 1, matches
    manager = matches[0]
    assert official_pid() is not None
    # The retired named queue has already exited. The old standalone manager's finalizer would
    # otherwise send CONT to that stale PID. Its existing U2 grader is a separate process.
    os.kill(manager, signal.SIGSTOP)
    print("Preserved the running U2 grader and retired the stale named-queue wakeup.", flush=True)
    to = study.root_for("current-size-u2")
    try:
        end = time.monotonic() + 7200
        while not (to / "reviews.json").is_file():
            if official_pid() is None:
                raise RuntimeError("Standalone grader ended without a complete result")
            if time.monotonic() > end:
                raise TimeoutError("U2 verification window expired")
            time.sleep(5)
        for label in ("u1", "u2"):
            status, verified = verify_stage("current-size-" + label)
            assert verified and status["status"] == "verified", status
        print("Verified both complete standalone stages. Named panels remain held.", flush=True)
    finally:
        if command(manager).endswith(pattern):
            os.kill(manager, signal.SIGTERM)


if __name__ == "__main__":
    main()
