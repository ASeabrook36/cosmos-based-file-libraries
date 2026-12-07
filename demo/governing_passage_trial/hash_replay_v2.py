"""Check possible tied diagnostic names across Python hash seeds against the exact sealed model inputs."""

import json
import os
import subprocess
import sys

from run_v2 import FIXTURE, OUT, run

from demo.governing_passage_trial.reader_v2 import GoverningLibrary


def one():
    lib = GoverningLibrary(FIXTURE / "corpus")
    changes = []
    try:
        for p in run.qc.load(OUT / "packets.json"):
            result = lib.pair(p["question"])
            assert result["base"] == p["base"]
            for a in run.ARMS:
                for k, v in result[a].items():
                    assert v == p[a][k], (p["id"], a, k)
            assert len(result["relations"]) == len(p["relations"])
            for x, y in zip(p["relations"], result["relations"], strict=True):
                assert {k: v for k, v in x.items() if k != "trigger"} == {k: v for k, v in y.items() if k != "trigger"}
                if x["trigger"] != y["trigger"]:
                    changes.append({"id": p["id"], "old": x["trigger"], "new": y["trigger"]})
    finally:
        lib.close()
    return changes


if __name__ == "__main__":
    if "--one" in sys.argv:
        print(json.dumps(one()))
    else:
        checked = {}
        for n in range(16):
            stdout = subprocess.check_output(
                [sys.executable, __file__, "--one"], env={**os.environ, "PYTHONHASHSEED": str(n)}
            )
            checked[str(n)] = json.loads(stdout)
        assert not checked["0"]
        result = {"testedHashSeeds": len(checked), "changesOutsideDiagnosticTrigger": 0, "diagnosticChanges": checked}
        target = OUT / "hash-replay.json"
        if "--verify" in sys.argv:
            assert run.qc.load(target) == result
        else:
            run.qc.save(target, result)
        print("All original model-visible packets and source targets reproduced under", len(checked), "hash seeds.")
