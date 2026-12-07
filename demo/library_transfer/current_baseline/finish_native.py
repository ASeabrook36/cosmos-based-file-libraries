"""Finish a bounded local two-lane trial after the two initial answer stages publish their receipts."""

import argparse
import concurrent.futures
import subprocess
import sys
import time

from demo.library_transfer.eval import study

from .trial import PANELS


def stagework(phase, name):
    stage = "current-v1-" + name
    mode = "verify-answers" if phase == "answer" else "verify-grades"
    for action in (phase, mode):
        cmd = [sys.executable, "-m", "demo.library_transfer.eval.study", action, "--stage", stage, "--workers", "1"]
        subprocess.run(cmd, cwd=study.ROOT, check=True)
    return stage, phase


def finish(selected):
    # The launching task owns one native worker on each initial mixed panel. Wait for both complete files.
    initial = [study.root_for("current-v1-" + k) / "answers.json" for k in ("primary", "unscoped")]
    while not all(p.is_file() for p in initial):
        time.sleep(30)
    active = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            needed = []
            for n, (_, base) in PANELS.items():
                if n not in selected:
                    continue
                here = study.root_for("current-v1-" + n)
                parent = study.root_for(base)
                if (here / "reviews.json").is_file():
                    continue
                if not (here / "answers.json").is_file():
                    needed.append((n, "answer", (parent / "answers.json").is_file()))
                else:
                    needed.append((n, "grade", (parent / "reviews.json").is_file()))
            if not needed and not active:
                return
            # Protect the primary and mixed-library experiments from later studies taking both native workers.
            for name, phase, ready in needed:
                if ready and name not in active.values() and len(active) < 2:
                    active[pool.submit(stagework, phase, name)] = name
            if active:
                finished, _ = concurrent.futures.wait(
                    active, timeout=30, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for f in finished:
                    active.pop(f)
                    print("Completed and replayed", *f.result(), flush=True)
            else:
                time.sleep(30)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panels", nargs="+", choices=PANELS)
    finish(cli.parse_args().panels)
