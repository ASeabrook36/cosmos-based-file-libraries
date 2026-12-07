"""Replay the recorded menu displays and direct search results as their frozen datasets become available."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo.library_transfer.eval import identical_prompts, study
from demo.library_transfer.eval.compact_finish import wait_for

from . import report, serving_cost, single_parity, transport


def closeout(cache):
    def confirm_tools(panel):
        path = study.root_for("menu-" + panel)
        wait_for(path / "selections.json")
        transport.replay(panel, cache)

    def confirm_new():
        out = study.root_for("menu-transfer-u2")
        wait_for(out / "source-freeze.json")
        single_parity.replay(["u2"], cache)
        serving_cost.measure("u2")

    def write_report():
        for panel in ("primary", "unscoped"):
            wait_for(study.root_for("menu-" + panel) / "menu-strong-comparison.json")
        report.render()

    def repeatability():
        for panel in ("unscoped", "external-c-scoped"):
            wait_for(study.root_for("append-" + panel) / "append-comparison.json")
        data = identical_prompts.compare(False)
        study.write_once(study.RECORDS / "identical-prompt-repeatability.json", data)
        print("Identical prompt outcomes", data["total"], flush=True)

    with ThreadPoolExecutor(max_workers=5) as workers:
        jobs = [workers.submit(confirm_tools, p) for p in ("primary", "unscoped")]
        jobs.extend(workers.submit(fn) for fn in (confirm_new, write_report, repeatability))
        for pending in jobs:
            pending.result()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path, required=True)
    closeout(cli.parse_args().cache)
