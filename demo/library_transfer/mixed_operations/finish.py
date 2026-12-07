"""Run the preregistered promotion after both complete hybrid library searches have landed."""

import argparse
import fcntl
import time

from demo.library_transfer.eval import study

from . import native, reach
from .reader import OUT


def run(wait, workers):
    with (OUT / "promotion.lock").open("a+") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        while not all((OUT / p / "hybrid/complete.json").exists() for p in "AB"):
            if not wait:
                raise SystemExit("Both complete hybrid searches are required for the promotion decision.")
            time.sleep(15)
        reach.run("hybrid")
        if study.read(OUT / "hybrid-reach.json")["nativeGate"]:
            native.run(workers, False)
        else:
            print("Too few relevant original sources were reachable. Retained all source-level results.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wait", action="store_true")
    cli.add_argument("--workers", type=int, choices=[1, 2], default=2)
    args = cli.parse_args()
    run(args.wait, args.workers)
