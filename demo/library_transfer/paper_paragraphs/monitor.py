"""Emit a verified report once for each set of complete paired blocks."""

import subprocess
import sys
import time

from . import native, prepare, score


def main():
    latest = None
    while True:
        covered = tuple(p for p in "AB" if (score.OUT / (p + ".json")).exists())
        if len(covered) == 2 and not (score.OUT / "pooled.json").exists():
            score.summarize("pooled", score.independent("A") + score.independent("B"))
        completed = tuple(
            p + str(b) for p in covered for b in (1, 2) if (native.stage(p, b) / "quota-guard.json").exists()
        )
        if completed and completed != latest:
            subprocess.run(
                [sys.executable, "-m", "demo.library_transfer.paper_paragraphs.report"],
                check=True,
                cwd=prepare.study.ROOT,
            )
            print("Verified paired blocks", completed, flush=True)
        latest = completed
        if len(completed) == 4:
            return
        time.sleep(40)


if __name__ == "__main__":
    main()
