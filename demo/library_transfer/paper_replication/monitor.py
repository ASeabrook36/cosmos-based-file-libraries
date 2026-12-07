"""Monitor already authorized local workers; verify full stages and finish offline comparisons."""

import fcntl
import json
import time
from pathlib import Path

from demo.library_transfer.eval import study

from . import matched_cost, native_report, ordinary
from .native import stage
from .selection import OUT


def held(root):
    with (root / "worker.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
        return False


def status(label):
    name = stage(label)
    root = study.root_for(name)
    des = study.read(root / "design.json")
    n = len(study.read(root / "questions.json")) * len(des["models"]) * len(des["arms"])
    fp = root / "sessions"
    answers = list((fp / "answer").rglob("receipt.json"))
    grads = list((fp / "review").rglob("receipt.json"))
    current = (
        "verified"
        if (root / "quota-guard.json").exists()
        else "grade replay"
        if (root / "reviews.json").exists()
        else "blind grading"
        if (root / "answers.json").exists()
        else "answering"
    )
    meter = Path("/private/tmp") / ("fli-library-transfer-" + name + "-20261206") / "meter"
    ms = sorted(meter.glob("*.json"))
    reading = json.loads(ms[-1].read_text()) if ms else {}
    return dict(
        panel=label,
        phase=current,
        answerReceipts=len(answers),
        expectedAnswers=n,
        reviewReceipts=len(grads),
        ownerActive=held(root),
        guard=[v["usedPercent"] for v in [reading.get("primary"), reading.get("secondary")] if v],
        latestAnswerTimestamp=max([0] + [f.stat().st_mtime for f in answers]),
        latestReviewTimestamp=max([0] + [f.stat().st_mtime for f in grads]),
    )


def main():
    announced = {}
    checked = set()
    while True:
        for label in ("A", "B"):
            if (OUT / "ordinary" / (label + "-results.json")).exists() and not (
                OUT / "matched-cost" / (label + ".json")
            ).exists():
                matched_cost.run(label)
                matched_cost.report()
                ordinary.report()
                print(label, "ordinary realized-cost comparison finished", flush=True)
        state = [status(lab) for lab in ("A", "B")]
        for r in state:
            k = (r["phase"], r["answerReceipts"] // 40, r["reviewReceipts"] // 15, r["ownerActive"])
            if announced.get(r["panel"]) != k:
                print(json.dumps(r), flush=True)
                announced[r["panel"]] = k
            if not r["ownerActive"] and r["phase"] != "verified":
                raise RuntimeError(f"{r['panel']} workers exited before complete metered verification")
        done = {r["panel"] for r in state if r["phase"] == "verified"}
        if done and done != checked:
            native_report.main()
            checked = done
        if len(done) == 2:
            return
        time.sleep(45)


if __name__ == "__main__":
    main()
