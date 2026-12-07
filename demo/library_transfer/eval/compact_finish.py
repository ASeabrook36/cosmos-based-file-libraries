"""Complete and replay one compact trial after launching its four-arm, full-budget answering stage."""

import argparse
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import study


def wait_for(path):
    while not path.exists():
        time.sleep(8)


def command(action, stage, workers):
    print(stage, action, flush=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.eval.study",
            action,
            "--stage",
            stage,
            "--workers",
            str(workers),
        ],
        check=True,
    )


def finish(panel):
    base = "compact-" + panel
    matched = base + "-matched"
    wait_for(study.root_for(base) / "answers.json")
    command("verify-answers", base, 4)

    def baseline_grades():
        wait_for(study.root_for(panel) / "reviews.json")
        command("grade", base, 5)
        command("verify-grades", base, 4)

    with ThreadPoolExecutor(max_workers=1) as work:
        initial = work.submit(baseline_grades)
        command("answer", matched, 8)
        command("verify-answers", matched, 4)
        initial.result()
    command("grade", matched, 7)
    command("verify-grades", matched, 4)
    subprocess.run(
        [sys.executable, "-m", "demo.library_transfer.eval.compact_outcomes", panel, "--graded"], check=True
    )
    print("Complete", panel, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "external-a"))
    finish(p.parse_args().panel)
