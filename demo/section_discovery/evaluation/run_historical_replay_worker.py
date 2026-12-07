"""Keep historical packet replay on a dedicated thread to preserve SQLite connection ownership."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run_native_historical_gsa as original
from quota_cli import digest, load, save
from run_native_depth import verify_trace

OriginalReplay = original.Replay
AMENDMENT = original.STUDY / "native-historical-gsa-replay-amendment.md"
FIRST_FREEZE = "fa901b99030be4b206a14b003d84cbdf034cc7575262239f2a477610c3ae1aa8"


class ReplayWorker:
    def __init__(self, corpus):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="historical-source-replay")
        self.reader = self.worker.submit(OriginalReplay, corpus).result()

    def run(self, mode, q, events, native):
        return self.worker.submit(self.reader.run, mode, q, events, native).result()


def main():
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("stage", choices=("qualify", "all", "publish", "replay"))
    p.add_argument("--library", required=True, type=Path)
    p.add_argument("--work", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a, _ = p.parse_known_args()
    freeze = a.work / "freeze.json"
    if freeze.is_file():
        assert digest(freeze.read_bytes()) == FIRST_FREEZE
    sidecar = {
        "reason": "SQLite connection must be replayed on its creating thread.",
        "originalFreezeSHA256": FIRST_FREEZE,
        "implementation": {
            str(k.relative_to(original.REPO)): digest(k.read_bytes()) for k in (AMENDMENT, Path(__file__))
        },
        "beforeFix": {"nativeAttempts": 24, "completedGradeFiles": 3, "signedJudgeCalls": 6},
        "difference": "Every call to the unchanged local replay helper now runs on the same dedicated thread.",
    }
    patch_file = a.work / "replay-amendment.json"
    original.Replay = ReplayWorker
    if a.stage == "qualify":
        gold = {q["id"]: q for q in load(original.PANEL / "gold.json")}
        traces = sorted((a.work / "sessions").glob("*/*/*/trace.json"))
        assert len(traces) == 24
        reader = ReplayWorker(a.library / "corpus")

        def check(path):
            model, mode, key = path.parent.relative_to(a.work / "sessions").parts
            t = verify_trace(path.parent, gold[key]["question"], mode, model, original.client.TEMPLATE)
            _, calls = reader.run(mode, gold[key], t["calls"], True)
            return sum("packetSHA256" in c for c in calls)

        with ThreadPoolExecutor(5) as pool:
            n = sum(pool.map(check, traces))
        print("Verified first-24 supplied native packets on the dedicated replay worker:", n)
        if not patch_file.is_file():
            save(patch_file, sidecar)
        assert load(patch_file) == sidecar
        return
    if a.stage == "replay":
        assert load(a.output)["executionAmendment"] == sidecar
    else:
        assert load(patch_file) == sidecar
    original.main()
    if a.stage == "publish":
        record = load(a.output)
        record["executionAmendment"] = sidecar
        save(a.output, record)


if __name__ == "__main__":
    main()
