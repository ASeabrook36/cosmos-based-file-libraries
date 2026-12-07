"""Finish both standalone samples with four native workers before the named samples."""

import concurrent.futures
import subprocess
import sys

from demo.library_transfer.eval import study


def run(panel, workers):
    stage = "current-size-" + panel
    out = study.root_for(stage)
    for phase, artifact in [("answer", "answers.json"), ("grade", "reviews.json")]:
        verify = "verify-answers" if phase == "answer" else "verify-grades"
        for action in [verify] if (out / artifact).exists() else [phase, verify]:
            cmd = [
                sys.executable,
                "-m",
                "demo.library_transfer.eval.study",
                action,
                "--stage",
                stage,
                "--workers",
                str(workers),
            ]
            subprocess.run(cmd, cwd=study.ROOT, check=True)
    return panel


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for panels in [("u1", "u2"), ("scope-b", "scope-c")]:
            jobs = [pool.submit(run, panel, 2) for panel in panels]
            for job in concurrent.futures.as_completed(jobs):
                print("Verified complete", job.result(), flush=True)
