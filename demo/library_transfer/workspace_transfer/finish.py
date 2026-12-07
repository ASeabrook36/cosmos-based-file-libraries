"""Resume the frozen transfer and its local model comparisons after source indexes are verified."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime

from . import interactive, offline
from .build import OUT, PANELS


def now():
    return datetime.now(UTC).isoformat()


def save(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def steps(stage):
    if stage == "pilot":
        yield "small pilot decisions", None, [interactive.RESULT / stage / "small-complete.json"]
    else:
        yield "freeze verified workspaces", ("freeze", "--wait"), [OUT / "freeze.json"]
        yield "source coverage", ("source_report",), [OUT / "source-build.json", OUT / "source-build.md"]
        yield "release questions", ("evaluate", "release"), [OUT / p / "evaluator/release.json" for p in PANELS]
        for p in PANELS:
            yield f"serve {p}", ("reader", p), [OUT / p / "serving-complete.json"]
        yield (
            "assess file retrieval and recompute",
            ("evaluate", "score", "--download"),
            [OUT / "evaluator/summary.json"],
        )
        yield "blind intent cards", ("evaluate", "intent"), [OUT / "evaluator/intent/blind.json"]
        yield "compare returned evidence", ("offline_queue", "strict"), [offline.OUT / stage / "all-readout.md"]
        yield (
            "small agent decisions",
            ("interactive", stage, "small"),
            [interactive.RESULT / stage / "small-complete.json"],
        )
    yield "large agent decisions", ("interactive", stage, "large"), [interactive.RESULT / stage / "large-complete.json"]
    yield "assess agent decisions", ("interactive_grade", stage), [interactive.RESULT / stage / "readout.md"]
    if stage == "strict":
        yield "summarize full transfer", ("report",), [OUT / "readout.md"]


def run(stage):
    root = OUT / "completion" / stage
    root.mkdir(exist_ok=True, parents=True)
    with (root / "driver.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        records = []
        state = dict(pid=os.getpid(), started=now(), finished=records)
        for label, command, outputs in steps(stage):
            state.update(stage=label, stageStarted=now(), status="running")
            save(root / "progress.json", state)
            if not all(p.is_file() for p in outputs):
                if command is None:
                    while not all(p.is_file() for p in outputs):
                        time.sleep(15)
                else:
                    module, *args = command
                    local = [sys.executable, "-u", "-m", __package__ + "." + module, *args]
                    try:
                        with (root / (module + ".log")).open("ab", buffering=0) as log:
                            if module in ("interactive", "interactive_grade"):
                                with (offline.OUT / "hardware-lane.lock").open("a+") as lane:
                                    fcntl.flock(lane, fcntl.LOCK_EX)
                                    subprocess.run(local, stdout=log, stderr=subprocess.STDOUT, check=True)
                            else:
                                subprocess.run(local, stdout=log, stderr=subprocess.STDOUT, check=True)
                        for p in outputs:
                            if not p.is_file():
                                raise FileNotFoundError(p)
                    except (OSError, subprocess.CalledProcessError) as e:
                        state.update(status="failed", error=str(e), ended=now())
                        save(root / "progress.json", state)
                        raise
            records.append(dict(stage=label, finished=now(), outputs=[str(p.relative_to(OUT.parent)) for p in outputs]))
        state.update(status="complete", ended=now())
        save(root / "progress.json", state)
        save(root / "complete.json", state)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["strict", "pilot"])
    run(cli.parse_args().stage)
