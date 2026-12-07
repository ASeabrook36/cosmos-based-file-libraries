"""Amortized provider-token accounting with explicit cache/output weights and a no-payback state."""

import argparse
import json
import math
import statistics
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def charge(usage, cache, output):
    i = usage["input_tokens"]
    c = usage.get("cached_input_tokens", 0)
    o = usage["output_tokens"]
    if not 0 <= c <= i:
        raise ValueError("Invalid cached-input count")
    return i - c + c * cache + o * output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--stage", type=Path, required=True)
    cli.add_argument("--ingest", type=Path)
    cli.add_argument("--arm", required=True)
    cli.add_argument("--out", type=Path)
    a = cli.parse_args()
    answers = read(a.stage / "answers.json")
    overhead = read(a.ingest / "usage.json") if a.ingest else []
    report = {"arm": a.arm, "estimates": []}
    if a.ingest:
        report["ingestion"] = {
            "calls": len(overhead),
            "sumModelSeconds": round(
                sum(x["modelMs"] if "modelMs" in x else x["elapsedMs"] for x in overhead) / 1000, 1
            ),
            "wall": read(a.ingest / "wall.json"),
            "receiptTokens": {
                k: sum(x["usage"].get(k, 0) for x in overhead)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens")
            },
            "indexRecordBytes": (a.ingest / "records.json").stat().st_size,
        }
    for tier in sorted({r["tier"] for r in answers}):
        for base in ("flat", "nearby"):
            pairs = {}
            for row in answers:
                if row["tier"] == tier and row["arm"] in (base, a.arm):
                    pairs.setdefault(row["id"], {})[row["arm"]] = row
            if not pairs:
                continue
            for cache, out_weight in [(1, 1), (0.1, 1), (0.1, 5)]:
                ds = [
                    charge(x[base]["usage"], cache, out_weight) - charge(x[a.arm]["usage"], cache, out_weight)
                    for x in pairs.values()
                ]
                incurred = sum(charge(x["usage"], cache, out_weight) for x in overhead)
                saved = statistics.mean(ds)
                report["estimates"].append(
                    {
                        "tier": tier,
                        "baseline": base,
                        "queriesPaired": len(ds),
                        "cacheWeight": cache,
                        "outputWeight": out_weight,
                        "addedIngestWeightedTokens": round(incurred),
                        "meanWeightedTokensSavedPerQuery": round(saved, 1),
                        "queriesToAmortizeIngest": math.ceil(incurred / saved) if saved > 0 else None,
                    }
                )
    value = json.dumps(report, indent=2) + "\n"
    if a.out:
        a.out.write_text(value)
    else:
        print(value)


if __name__ == "__main__":
    main()
