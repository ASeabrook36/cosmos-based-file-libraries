"""Finish frozen comparisons within the remaining included allowance after the bulk run stops."""

import argparse
import fcntl
import os
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

STAGES = {
    "menu-core-u1",
    "menu-core-u2",
    "u1-base",
    "u2-base",
    "raw-u1",
    "raw-u2",
    "current-size-u1",
    "current-size-u2",
    "current-size-scope-b",
    "current-size-scope-c",
    "native-financial-rows",
    "conversation-a",
    "conversation-b",
    "scan-a",
    "visual-a",
    "visual-b",
}
LIMITS = [(96, 6), (98, 2), (99, 1)]
GLOBAL = Path("/private/tmp/fli-library-included-supplement-20261206")
LOCAL = threading.local()


def allowed(reading):
    windows = [r["usedPercent"] for r in (reading.get("primary"), reading.get("secondary")) if r]
    if reading.get("limitId") != "codex" or reading.get("spendControlReached") is not False or not windows:
        return 0
    if not all(type(v) in (int, float) and 0 <= v < 100 for v in windows):
        return 0
    used = max(windows)
    return next((n for limit, n in LIMITS if 90 <= used < limit), 0)


@contextmanager
def lease():
    GLOBAL.mkdir(exist_ok=True)
    while True:
        limit = allowed(study.qc.rate_limits())
        if not limit:
            raise RuntimeError("No included allowance available for this supplemental phase")
        for index in range(limit):
            lock = (GLOBAL / str(index)).open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.close()
                continue
            try:
                yield index
            finally:
                lock.close()
            return
        time.sleep(2)


@contextmanager
def metered(out, freeze, cap):
    stage = out.name
    phase = out / "included-supplement"
    study.write_once(
        phase / "protocol.json",
        {
            "priorFreeze": study.filehash(freeze),
            "bulkGuardPercent": cap,
            "supplementGlobalSlotsBelowPercent": [list(row) for row in LIMITS],
            "implementation": study.filehash(Path(__file__)),
            "endpoint": "Identical frozen answer and blind review prompts, using only missing receipts.",
        },
    )
    real_call = study.native.live.call_model

    def call(work, folder, prompt, schema, *, model):
        with lease() as slot:
            LOCAL.slot, LOCAL.folder = slot, str(folder.relative_to(work))
            try:
                return real_call(work, folder, prompt, schema, model=model)
            finally:
                del LOCAL.slot, LOCAL.folder

    def meter(work):
        reading = study.qc.rate_limits()
        count = allowed(reading)
        slot = getattr(LOCAL, "slot", None)
        # A lease already granted just before a concurrency threshold can finish its response.
        # The hard admission ceiling still applies before every transport attempt.
        if not count:
            raise RuntimeError("Included-quota admission stopped before model execution")
        study.qc.save(
            phase / "meter" / f"{time.time_ns()}-{os.getpid()}.json",
            {
                "stage": stage,
                "folder": getattr(LOCAL, "folder", None),
                "slot": slot,
                "reading": reading,
            },
        )
        return reading

    with patch.object(study.native.live, "call_model", call), patch.object(study.native.live, "meter", meter):
        yield


def run(stage, workers):
    if stage not in STAGES:
        raise ValueError("Unknown supplemental study")
    out = study.root_for(stage)
    if stage.startswith("visual-"):
        from demo.library_transfer.visual_source import grade_validation, trial

        panel = stage[-1].upper()
        if panel == "B":
            first = study.read(study.root_for("visual-a") / "results.json")
            if max(first[k]["supported"] for k in ("serial", "layout", "page")) < first["ocr"]["supported"] + 4:
                raise ValueError("The original first panel did not reach its promotion criterion")
        rendered = str(Path("/private/tmp/library-public-bench/visual-source"))
        with metered(out, out / "design.json", study.native.live.USAGE_CEILING):
            for action in ("answer", "verify-answers", "grade", "verify-grades"):
                if action == "answer" and (out / "answers.json").exists():
                    continue
                if action == "grade" and (out / "reviews.json").exists():
                    continue
                args = ["visual", action, "--panel", panel, "--rendered", rendered, "--workers", str(min(3, workers))]
                with patch.object(sys, "argv", args):
                    (grade_validation.main if "grade" in action else trial.main)()
        return
    design, _ = study.verify_seal(out)
    instructions, rules, evidence = study.native.INSTRUCTION, study.RULES, None
    if stage == "native-financial-rows":
        sys.path.insert(0, str(study.HERE))
        from demo.library_transfer.eval import native_financial_rows as finance

        instructions, rules = finance.INSTRUCTION, finance.RULES

        def evidence(row, packet):
            return packet[row["arm"]]["neutralEvidence"]
    elif stage.startswith("conversation-"):
        from demo.library_transfer.conversation import trial

        rules = trial.RULES
    elif stage == "scan-a":
        from demo.library_transfer.page_layout import trial

        rules = trial.GEOMETRY_RULES
        geometry = study.read(study.ROOT / design["fixture"] / "geometry.json")

        def evidence(row, packet):
            return trial.neutral(row, packet, geometry)

    if design["instructions"] != instructions or design["grading"] != rules:
        raise RuntimeError("Supplemental invocation differs from the original sealed prompt configuration")

    with (
        study.context(out, stage),
        patch.object(study.native, "INSTRUCTION", instructions),
        patch.object(study, "RULES", rules),
        metered(out, out / "freeze.json", design["quotaGuardPercent"]),
    ):
        if not (out / "answers.json").exists():
            study.answers(out, stage, True, workers)
        study.answers(out, stage, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers, visible_evidence=evidence)
        study.grades(out, False, workers, visible_evidence=evidence)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=sorted(STAGES))
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    args = cli.parse_args()
    run(args.stage, args.workers)
