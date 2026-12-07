"""Sequentially run local Qwen trials and their blind source assessments with one hardware lane."""
import argparse
import fcntl
from time import sleep

from . import offline, offline_calibration, offline_grades, offline_latency, offline_results, offline_study


def sequence(stage):
    with (offline.OUT/"hardware-lane.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for size in offline.MODELS:
            offline_study.physical(stage,"all",size)
        offline_grades.cards(stage,"all")
        if stage in ("pilot","strict"):
            offline_calibration.form(stage)
        offline_grades.review(stage,"all")
        offline_results.results(stage,"all")
        offline_latency.measure(stage)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stages", nargs="+", choices=["pilot","activated","strict"])
    args=p.parse_args()
    for s in args.stages:
        if s=="strict":
            base=offline_study.study.RECORDS/"workspace-transfer"
            for persona in offline_study.FRESH:
                for filename in ["serving-complete.json","offline-evidence.jsonl.gz","evaluator/eligibility.json"]:
                    while not (base/persona/filename).is_file():
                        sleep(20)
        sequence(s)
