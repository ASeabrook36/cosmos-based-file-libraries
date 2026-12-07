"""Compare the original and explicit stopping instruction on paired source-identical searches."""

import json
import random
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[3]
RECORDS = ROOT / "records"


def load_panel(label):
    p = RECORDS / ("local-context-" + label + "-20261203.json")
    q = p.with_name(p.name.replace("-20261203", "-contiguous-20261203"))
    data = json.loads(p.read_bytes())
    alt = json.loads(q.read_bytes())
    digest = sha256(p.read_bytes()).hexdigest()
    assert alt["primarySHA256"] == digest
    alternate = {(t["model"], t["id"], t["repeat"]): t for t in alt["trials"] if t["arm"] == "context"}
    rows = {}
    for row in data["trials"]:
        if row["arm"] != "context":
            continue
        k = row["model"], row["id"], row["repeat"]
        audit = alternate[k]
        grade = audit.get("review", {}).get("grade", row)
        rows[k] = {
            "supported": audit["pass"],
            "strictPass": row["pass"],
            "facts": all(c["correct"] for c in grade["claims"]),
            "calls": len(row["actions"]),
            "firstSHA256": row["actions"][0]["responseSHA256"],
            "seconds": row["wallSeconds"],
            "tokens": row["usage"],
            "category": row["category"],
        }
    assert set(rows) == set(alternate)
    return rows, {"primarySHA256": digest, "sensitivitySHA256": sha256(q.read_bytes()).hexdigest()}


def aggregate(rows):
    tokens = Counter()
    for r in rows:
        tokens.update(r["tokens"])
    return {
        "n": len(rows),
        "supported": sum(r["supported"] for r in rows),
        "strict": sum(r["strictPass"] for r in rows),
        "facts": sum(r["facts"] for r in rows),
        "meanCalls": round(mean(r["calls"] for r in rows), 3),
        "stoppedAfterFirstSearch": sum(r["calls"] == 1 for r in rows),
        "medianSeconds": round(median(r["seconds"] for r in rows), 2),
        "providerTokens": dict(tokens),
    }


def comparison(left, right):
    assert left.keys() == right.keys()
    out = {}
    for model in sorted({k[0] for k in left}):
        keys = sorted(k for k in left if k[0] == model)
        by_q = defaultdict(list)
        for k in keys:
            assert left[k]["firstSHA256"] == right[k]["firstSHA256"], k
            by_q[k[1]].append(int(right[k]["supported"]) - int(left[k]["supported"]))
        deltas = [mean(v) for v in by_q.values()]
        rng = random.Random(14129)
        sample = sorted(mean(rng.choices(deltas, k=len(deltas))) for _ in range(6000))
        out[model] = {
            "ordinary": aggregate([left[k] for k in keys]),
            "checked": aggregate([right[k] for k in keys]),
            "pairedGains": sum(not left[k]["supported"] and right[k]["supported"] for k in keys),
            "pairedLosses": sum(left[k]["supported"] and not right[k]["supported"] for k in keys),
            "supportedDeltaPP": round(100 * mean(deltas), 1),
            "questionClustered95PP": [round(100 * sample[i], 1) for i in (149, 5849)],
            "pairedByQuestion": {key: values for key, values in sorted(by_q.items())},
        }
    return out


def main():
    result = {}
    for block in ("mixed", "zip-collisions"):
        label = "mixed" if block == "mixed" else "policy-" + block + "-ordinary"
        left, lid = load_panel(label)
        right, rid = load_panel("policy-" + block + "-checked")
        result[block] = {"sourceReceipts": {"ordinary": lid, "checked": rid}, "models": comparison(left, right)}
    dest = RECORDS / "local-context-stopping-comparison-20261203.json"
    dest.write_text(
        json.dumps({"comparison": result, "firstPacketsByteIdentical": True, "azureSpendUSD": 0}, indent=2) + "\n"
    )
    for k, v in result.items():
        print(
            k,
            {
                m: (x["ordinary"]["supported"], x["checked"]["supported"], x["pairedGains"], x["pairedLosses"])
                for m, x in v["models"].items()
            },
        )


if __name__ == "__main__":
    main()
