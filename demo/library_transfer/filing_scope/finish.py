"""Collect both complete width runs before scoring, with optional waiting for local rebuilds."""

import argparse
import time

from .index import WIDTHS, lock
from .prepare import OUT
from .score import score


def finish(kind, wait):
    inputs = [OUT / f"{kind}-search-{width}.json" for width in WIDTHS]
    while not all(f.exists() for f in inputs):
        if not wait:
            raise SystemExit("The two whole-library search widths are not complete")
        time.sleep(15)
    with lock(f"score-{kind}.lock"):
        if not (OUT / f"{kind}-outcomes.json").exists():
            score(kind)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["bm25", "hybrid"])
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    finish(args.kind, args.wait)
