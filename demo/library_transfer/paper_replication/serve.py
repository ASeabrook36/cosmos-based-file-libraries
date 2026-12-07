"""Assign two included-quota native lanes to one fully frozen paper panel, with a process lock."""

import argparse
import fcntl
import time

from demo.library_transfer.eval import study

from .native import run, stage
from .selection import OUT


def serve(panel):
    release = OUT / "retrieval-lock.json"
    assert release.is_file()
    name = stage(panel)
    root = study.root_for(name)
    root.mkdir(exist_ok=True)
    with (root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + 7200
        while not (root / "freeze.json").is_file():
            if time.monotonic() >= deadline:
                raise TimeoutError("No verified full panel was released for native evaluation")
            time.sleep(5)
        run(panel, workers=2)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("A", "B"))
    serve(cli.parse_args().panel)
