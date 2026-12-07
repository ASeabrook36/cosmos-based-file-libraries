"""Resume the sealed comparison after the included account window changed, preserving both meter histories."""

import argparse
import os
import threading
import time
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import financial_wire_native as trial
from demo.library_transfer.eval import study

WINDOW = 1797209647


def run(workers):
    out = trial.OUT
    design, _ = study.verify_seal(out)
    assert design["instructions"] == trial.INSTRUCTION and design["grading"] == trial.RULES
    prior = out / "partial-answer-audit-51.json"
    assert study.read(prior)["verifiedAnswers"] == 51
    dest = out / "fresh-window"
    study.write_once(
        dest / "protocol.json",
        dict(
            priorFreeze=study.filehash(out / "freeze.json"),
            prior51SHA256=study.filehash(prior),
            previousMeter=study.filehash(out / "included-supplement" / "protocol.json"),
            newPrimaryResetAt=WINDOW,
            includedOnlyCutoff=study.native.live.USAGE_CEILING,
            maxWorkers=3,
            implementationSHA256=study.filehash(Path(__file__)),
            change="Operator confirmed an included period refresh. Resume missing receipts only under the original "
            "bulk included-quota admission check, plus this specific fresh-window identity check. All physical "
            "prompts, source views, models and grading are unchanged. The 51 existing receipts retain their "
            "original per-attempt meter observations.",
        ),
    )
    original_meter = study.native.live.meter
    original_call = study.native.live.call_model
    local = threading.local()

    def meter(work):
        reading = original_meter(work)
        if reading["primary"]["resetsAt"] != WINDOW or reading["primary"]["windowDurationMins"] != 10080:
            raise RuntimeError("Included account window changed again. Reassess before dispatch.")
        study.qc.save(
            dest / "meter" / f"{time.time_ns()}-{os.getpid()}.json",
            dict(stage=trial.STAGE, folder=getattr(local, "folder", None), reading=reading),
        )
        return reading

    def call(work, folder, prompt, schema, *, model):
        local.folder = str(folder.relative_to(work))
        try:
            return original_call(work, folder, prompt, schema, model=model)
        finally:
            del local.folder

    with (
        study.context(out, trial.STAGE),
        patch.object(study.native, "INSTRUCTION", trial.INSTRUCTION),
        patch.object(study, "RULES", trial.RULES),
        patch.object(study.native.live, "meter", meter),
        patch.object(study.native.live, "call_model", call),
    ):
        if not (out / "answers.json").exists():
            study.answers(out, trial.STAGE, True, workers)
        study.answers(out, trial.STAGE, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers, visible_evidence=trial.grade_evidence)
        study.grades(out, False, workers, visible_evidence=trial.grade_evidence)
    trial.report()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--workers", type=int, default=3, choices=[1, 2, 3])
    run(args.parse_args().workers)
