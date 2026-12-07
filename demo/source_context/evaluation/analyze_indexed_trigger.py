"""Separate changes in an automatic lookup's answers and cost by whether its opening packet actually changed."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from explain_full_library import lines

RECORDS = Path(__file__).resolve().parents[3] / "records"


def metrics(rows):
    return {
        "n": len(rows),
        "fullySupported": sum(r["pass"] for r in rows),
        "facts": sum(all(c["correct"] for c in r["grade"]["claims"]) for r in rows),
        "successfulCalls": sum("packetSHA256" in c for r in rows for c in r["calls"]),
        "emittedCalls": sum(len(r["calls"]) for r in rows),
        "totalInput": sum(r["usage"]["input_tokens"] for r in rows),
        "uncachedInput": sum(r["usage"]["input_tokens"] - r["usage"]["cached_input_tokens"] for r in rows),
        "outputTokens": sum(r["usage"]["output_tokens"] for r in rows),
        "medianSeconds": median(r["elapsedSeconds"] for r in rows),
    }


def main():
    path = RECORDS / "local-context-indexed-mixed-library-20261203.json"
    data = json.loads(path.read_bytes())
    grouped = defaultdict(dict)
    for t in data["trials"]:
        grouped[t["model"], t["id"]][t["config"]] = t
    counts = defaultdict(list)
    detail = []
    for (model, key), rows in sorted(grouped.items()):
        a, b = rows["library"], rows["indexed"]
        p, q = a["calls"][0], b["calls"][0]
        assert a["openingVerbatim"] and b["openingVerbatim"]
        changed = p["packetSHA256"] != q["packetSHA256"]
        assert changed == ("indexedRows" in q)
        old, new = lines(p["sources"]), lines(q["sources"])
        assert old <= new
        counts[model, "changedOpening" if changed else "identicalOpening"].append((a, b))
        detail.append(
            {
                "model": model,
                "id": key,
                "changedOpening": changed,
                "extraOriginalLines": len(new - old),
                "automaticallyIncludedRows": q.get("indexedRows", {}).get("includedRows", 0),
                "laterAutomaticRows": sum("indexedRows" in c for c in b["calls"][1:]),
                "ordinaryPass": a["pass"],
                "indexedPass": b["pass"],
            }
        )
    out = defaultdict(dict)
    for (model, group), pairs in counts.items():
        out[model][group] = {m: metrics([p[i] for p in pairs]) for i, m in enumerate(["library", "indexed"])}
    result = {
        "primarySHA256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "byModel": out,
        "pairs": detail,
        "scope": (
            "Post-hoc mechanism audit. Matched ordinary-library and indexed-library prompts and tool schemas, "
            "split by verified first response hash. Independent generations can differ even with identical "
            "tools and sources."
        ),
    }
    target = RECORDS / "local-context-indexed-trigger-20261203.json"
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
