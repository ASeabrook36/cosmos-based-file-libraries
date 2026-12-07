"""Complete one evidence-menu panel and replay each native decision against its original prompt."""

import argparse
import subprocess
import sys

from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for


def execute(module, *args):
    print(module, *args, flush=True)
    subprocess.run([sys.executable, "-m", "demo.library_transfer.evidence_menu." + module, *args], check=True)


def finish(panel, workers):
    count = str(workers)
    parent = study.root_for(panel)
    execute("selector", panel, "verify", "--wave", "first", "--workers", "2")
    execute("selector", panel, "run", "--wave", "rest", "--workers", count)
    execute("selector", panel, "verify", "--wave", "all", "--workers", "4")
    execute("trial", panel, "freeze")
    wait_for(parent / "answers.json")
    execute("trial", panel, "answer", "--workers", count)
    execute("trial", panel, "verify-answers", "--workers", "4")
    wait_for(parent / "reviews.json")
    execute("trial", panel, "grade", "--workers", count)
    execute("trial", panel, "verify-grades", "--workers", "4")
    execute("outcomes", panel)
    wait_for(study.root_for("raw-" + panel) / "raw-comparison.json")
    execute("outcomes", panel, "--strong")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=("primary", "unscoped"))
    cli.add_argument("--workers", type=int, default=3, choices=range(1, 9))
    args = cli.parse_args()
    finish(args.panel, args.workers)
