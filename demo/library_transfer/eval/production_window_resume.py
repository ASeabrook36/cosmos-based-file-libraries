"""Replay frozen production-window inputs and resume missing receipts with the original included-only guard."""

import argparse

from demo.library_transfer.eval import production_window_native as trial
from demo.library_transfer.eval import study


def run(panel, workers):
    out = trial.stage(panel)
    design, _ = study.verify_seal(out)
    assert study.filehash(out / "source-replay.json") == study.read(out / "freeze.json")["sourceReplaySHA256"]
    study.write_once(
        out / "meter-precision-note.json",
        dict(
            priorFreeze=study.filehash(out / "freeze.json"),
            originalIncludedCutoff=design["quotaGuardPercent"],
            origin="The provider reported a one-second variation in the future reset timestamp at 5% usage. "
            "Repeated live observations confirmed the same 10,080-minute included period. Use the repository's "
            "original per-attempt guard to continue. Every existing answer prompt, corpus and grade is retained.",
        ),
    )
    with study.context(out, out.name):
        if not (out / "answers.json").exists():
            study.answers(out, out.name, True, workers)
        study.answers(out, out.name, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)
        trial.meters.capture(out.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=trial.PANELS)
    p.add_argument("--workers", type=int, choices=[1, 2], default=2)
    a = p.parse_args()
    run(a.panel, a.workers)
