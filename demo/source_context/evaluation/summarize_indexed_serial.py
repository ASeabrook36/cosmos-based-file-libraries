"""Summarize the predeclared serial crossover with paired measures and local replay costs."""

import argparse
import json
import statistics
from collections import Counter
from pathlib import Path


def median(values, digits=3):
    return round(statistics.median(values), digits) if values else None


def describe(rows, pairs):
    complete = [r for r in rows if r["status"] == "completed"]
    by = {}
    for mode in ("library", "indexed"):
        group = [r for r in complete if r["mode"] == mode]
        use = Counter()
        for r in group:
            use.update(r["usage"])
        replay = [c["separateWarmLocalReplayMs"] for r in group for c in r["calls"] if "separateWarmLocalReplayMs" in c]
        ins = use.get("input_tokens", 0)
        cached = use.get("cached_input_tokens", 0)
        by[mode] = {
            "completed": len(group),
            "fullySupported": sum(r["fullySupported"] is True for r in group),
            "factual": sum(r["facts"] is True for r in group),
            "graded": sum(r["fullySupported"] is not None for r in group),
            "medianWallSeconds": median([r["elapsedSeconds"] for r in group]),
            "medianWarmReplayCallMilliseconds": median(replay),
            "verifiedCalls": len(replay),
            "totalInputTokens": ins,
            "totalCachedInputTokens": cached,
            "totalUncachedInputTokens": ins - cached,
            "totalOutputTokens": use.get("output_tokens", 0),
            "cachedFractionOfInput": round(cached / ins, 4) if ins else None,
        }
    return {
        "arms": by,
        "completedPairs": len(pairs),
        "indexedFaster": sum(p["secondsIndexedMinusLibrary"] < 0 for p in pairs),
        "medianDeltaWallSeconds": median([p["secondsIndexedMinusLibrary"] for p in pairs]),
        "medianDeltaInputTokens": median([p["inputIndexedMinusLibrary"] for p in pairs], 1),
        "medianDeltaCachedInputTokens": median([p["cachedInputIndexedMinusLibrary"] for p in pairs], 1),
        "medianDeltaUncachedInputTokens": median(
            [p["inputIndexedMinusLibrary"] - p["cachedInputIndexedMinusLibrary"] for p in pairs], 1
        ),
        "byStartingMode": {
            mode: {
                "n": len(z := [p for p in pairs if p["firstMode"] == mode]),
                "medianDeltaWallSeconds": median([p["secondsIndexedMinusLibrary"] for p in z]),
            }
            for mode in ("library", "indexed")
        },
    }


def summarize(raw):
    rows, pairs = raw["sessions"], raw["completedPairs"]
    return {
        "planned": raw["planned"],
        "closedAttempts": raw["attemptedClosed"],
        "completed": raw["completed"],
        "graded": raw["graded"],
        "initialLocalIndexBuildMs": raw["localIndexBuildMs"],
        "overall": describe(rows, pairs),
        "byModel": {
            m: describe([r for r in rows if r["model"] == m], [p for p in pairs if p["model"] == m])
            for m in raw["freeze"]["models"]
        },
        "byQuestion": {
            q: describe([r for r in rows if r["id"] == q], [p for p in pairs if p["id"] == q])
            for q in raw["freeze"]["cases"]
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("receipt", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    data = json.dumps(summarize(json.loads(a.receipt.read_bytes())), indent=2) + "\n"
    if a.output:
        a.output.write_text(data)
    else:
        print(data, end="")
