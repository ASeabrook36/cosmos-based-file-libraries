"""Count eligible hidden questions using public per-scenario counts, never downstream question payloads."""
import argparse
import json

from . import reserve
from .reserve_transfer import OUT


def run(download):
    source = reserve.CACHE / "build-task-unit-index.jsonl"
    ref = reserve.resources(False)["task_units.jsonl"]
    if not source.is_file():
        if not download:
            raise FileNotFoundError(source)
        b, _ = reserve.request(f"{reserve.HOST}{reserve.BUILD_REPO}/resolve/{reserve.BUILD}/task_units.jsonl")
        reserve.verify_original(b,ref)
        source.write_bytes(b)
    payload = source.read_bytes()
    reserve.verify_original(payload,ref)
    summary = [json.loads(line) for line in payload.splitlines()]
    assert len(summary) == 100 and all("question" not in r and "gold_answer" not in r for r in summary)
    by_id = {str(r["source_task_id"]):r["hidden_task_count"] for r in summary}
    assert len(by_id)==100 and sum(by_id.values())==1151
    locked = json.loads((OUT/"reservation.json").read_bytes())
    stats = {}
    for panel,m in locked["profiles"].items():
        official, strict = m["fullHiddenSourceScenarios"], m["strictHiddenScenarios"]
        n = sum(by_id[s] for s in official)
        assert n==m["fullHiddenTaskCount"]
        stats[panel] = {"fullHiddenQuestions":n,"strictHiddenQuestions":sum(by_id[s] for s in strict),
                        "strictHiddenPerScenario":{s:by_id[s] for s in strict},
                        "omittedHiddenScenarios":sorted(set(official)-set(strict),key=int)}
    print(json.dumps(stats,indent=2))
    reserve.persist(OUT/"strict-cohort.json", {
        "reservationSHA256":reserve.sha((OUT/"reservation.json").read_bytes()),
        "publicCountIndexSHA256":reserve.sha(payload),"profiles":stats})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--download-public-counts",action="store_true")
    run(p.parse_args().download_public_counts)
