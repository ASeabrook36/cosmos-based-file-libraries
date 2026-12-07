"""Replay every source packet under counterbalanced arm order, then record local rank and packing times."""

import hashlib
import json
from collections import defaultdict
from statistics import median, quantiles
from unittest.mock import patch

from . import digest
from .freeze import save
from .select import OUT


def main():
    questions = json.loads((OUT / "selection.json").read_text())["questions"]
    arms = digest.NAMES
    samples = defaultdict(list)
    for n in range(3):
        order = sorted(questions, key=lambda q: hashlib.sha256((str(n) + "/" + q["id"]).encode()).hexdigest())
        for i, q in enumerate(order):
            rotation = (n + i) % len(arms)
            original = json.loads((OUT / "digest" / "receipts" / (q["id"] + ".json")).read_text())
            with patch.object(digest, "NAMES", arms[rotation:] + arms[:rotation]):
                fresh = digest.views(q)
            for arm in arms:
                a = fresh["views"][arm]
                b = original["views"][arm]
                assert a["text"] == b["text"] and a["sources"] == b["sources"] and a["tokens"] == b["tokens"]
                samples[arm].append(a["retrievalMs"])
        print("Verified timing replay", n + 1, flush=True)
    out = {
        k: dict(n=len(v), medianMs=round(median(v), 3), p90Ms=round(quantiles(v, n=10, method="inclusive")[8], 3))
        for k, v in samples.items()
    }
    save(
        OUT / "digest" / "counterbalanced-timing.json",
        dict(
            arms=out,
            setting=(
                "Three complete local rank-and-pack replays on each paper, "
                "with source-derived indexes rebuilt per traversal. Arm order rotates by paper and pass. "
                "Every returned source character equals the initial receipt."
            ),
        ),
    )
    print(out)


if __name__ == "__main__":
    main()
