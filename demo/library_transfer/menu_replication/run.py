"""Run or replay two verified-menu lanes or two matched ordinary lanes on fresh public sources."""

import argparse
import fcntl
import subprocess
import sys
import time
from contextlib import contextmanager
from unittest.mock import patch

from demo.library_transfer.capability_panel import parity, service, trial
from demo.library_transfer.eval import study

from . import bank


@contextmanager
def active_file_prompt():
    """Give the one-response reader the same explicit file identity as the MCP reader."""
    scopes = {}
    for row in study.read(bank.ORDINARY / "packets.json"):
        for arm in ("flat", "nearby"):
            key = row["question"], row[arm]["text"]
            identity = f"Active source document {row['document']}. {row['title']}"
            assert key not in scopes or scopes[key] == identity
            scopes[key] = identity

    def prompt(question, packet):
        return (
            f"{study.native.INSTRUCTION}\n\n{scopes[question, packet]}\n\n"
            f"Question\n{question}\n\nSource excerpts\n{packet}"
        )

    with patch.object(study.native, "prompt", prompt):
        yield


def paper_workers_released():
    for suffix in ("a", "b"):
        out = study.root_for("paper-section-" + suffix)
        if not (out / "quota-guard.json").exists():
            return False
        with (out / "worker.lock").open("r") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
    return True


def run(stage, action):
    out = {"interactive": bank.MAIN, "ordinary": bank.ORDINARY}[stage]
    if action == "parity":
        with bank.mapped(), patch.object(service, "SUPPLEMENT", ()):
            parity.check()
        return
    with (out / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        study.verify_seal(out)
        if action == "live":
            assert study.native.live.USAGE_CEILING == 90
            assert (bank.MAIN / "stdio-parity.json").is_file()
            while not paper_workers_released():
                time.sleep(30)
        with bank.mapped(), active_file_prompt():
            if action == "live" and not (out / "quota-guard.json").exists():
                trial.run(out.name, "live", workers=2)
            trial.run(out.name, "verify", workers=2)
        if action == "live" and not (out / "quota-guard.json").exists():
            subprocess.run(
                [sys.executable, str(study.HERE / "meters.py"), "--stage", out.name],
                cwd=study.ROOT,
                check=True,
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("interactive", "ordinary"))
    cli.add_argument("action", choices=("live", "verify", "parity"))
    args = cli.parse_args()
    run(args.stage, args.action)
