"""Finish all local reader comparisons, then run and replay the presealed serial native timing panel."""

import subprocess
import sys

from . import study
from .compact_finish import wait_for


def execute(module, *args):
    print(module, *args, flush=True)
    subprocess.run([sys.executable, "-m", "demo.library_transfer.eval." + module, *args], check=True)


def finish():
    for panel in ("primary", "external-a"):
        wait_for(study.root_for("compact-" + panel) / "compact-comparison.json")
    execute("compact_report")
    for panel in ("primary", "unscoped", "external-b-scoped"):
        wait_for(study.root_for("raw-" + panel) / "raw-comparison.json")
    execute("raw_report")
    for panel in ("unscoped", "external-c-scoped"):
        wait_for(study.root_for("append-" + panel) / "append-comparison.json")
    execute("append_report")
    execute("compact_crossover", "run")
    execute("compact_crossover", "verify")
    execute("compact_report", "--with-timing")


if __name__ == "__main__":
    finish()
