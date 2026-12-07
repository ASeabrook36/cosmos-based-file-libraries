"""Observe the four reserved native lanes, then verify and materialize the end-to-end report."""

import fcntl
import time

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication import answer_evidence, native_report
from demo.library_transfer.paper_replication.monitor import status as paper_status
from demo.library_transfer.paper_replication.selection import OUT as PAPERS

from . import bank, report


def state(stage):
    with (stage / "worker.lock").open("r") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            owned = False
        except BlockingIOError:
            owned = True
    return dict(
        owner=owned,
        phase="finished"
        if (stage / "quota-guard.json").exists()
        else "grading"
        if (stage / "answers.json").exists()
        else "answering",
        answers=sum(1 for _ in (stage / "sessions" / "answer").rglob("receipt.json")),
        reviews=sum(1 for _ in (stage / "sessions" / "review").rglob("receipt.json")),
    )


def supervise():
    latest = None
    while True:
        paper = [paper_status(lab) for lab in "AB"]
        if all(r["phase"] == "verified" for r in paper):
            if not (PAPERS / "results" / "native-A-B.md").exists():
                native_report.main()
            if not (PAPERS / "results" / "answer-evidence.md").exists():
                answer_evidence.main()
        stat = [state(st) for st in [bank.MAIN, bank.ORDINARY]]
        for st, rec in zip((bank.MAIN, bank.ORDINARY), stat, strict=True):
            if not rec["owner"] and rec["phase"] != "finished":
                raise RuntimeError(f"{st.name} workers stopped before the metered answers and grades were complete")
        marker = [(r["panel"], r["phase"], r["reviewReceipts"] // 20) for r in paper] + [
            (r["phase"], r["answers"] // 20, r["reviews"] // 15) for r in stat
        ]
        if marker != latest:
            print(
                "Paper",
                [(r["panel"], r["phase"], r["reviewReceipts"]) for r in paper],
                "new menu and ordinary",
                stat,
                flush=True,
            )
            latest = marker
        if all(r["phase"] == "finished" for r in stat):
            d = report.compile_results()
            study.write_once(bank.MAIN / "replication-results.json", d)
            (bank.MAIN / "replication-results.md").write_text(report.render(d))
            print("All metered stages complete", flush=True)
            return
        time.sleep(45)


if __name__ == "__main__":
    supervise()
