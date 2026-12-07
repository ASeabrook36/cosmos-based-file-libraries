"""Replay each recorded sequence of requests unchanged against both frozen serial-study surfaces."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from fli_demo.indexed_library_mcp import IndexedServer


def sha(v):
    raw = json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def run(library, receipt):
    trials = json.loads(receipt.read_bytes())
    servers = {m: IndexedServer(library / "corpus", m, 4) for m in ("library", "indexed")}
    by = defaultdict(Counter)
    comparisons = []
    for t in trials["sessions"]:
        actual = t["mode"]
        for s in servers.values():
            s.remaining = 4
            s.history.clear()
        counts = by[t["id"]]
        counts["trajectories"] += 1
        changed = []
        for i, r in enumerate(t["calls"]):
            answers = {}
            for m, s in servers.items():
                try:
                    out = s.call(r["tool"], r["arguments"])
                except ValueError as err:
                    answers[m] = {"error": str(err)}
                    continue
                answers[m] = {
                    "packetSHA256": sha(out),
                    "sourceSHA256": sha(out.get("sources", [])),
                    "indexedMatched": out.get("indexedRows", {}).get("matchedRows"),
                }
            if r.get("packetSHA256"):
                assert answers[actual]["packetSHA256"] == r["packetSHA256"]
            elif "localRejection" in r:
                assert answers[actual].get("error") == r["localRejection"]
            counts["requests"] += 1
            counts["searches"] += r["tool"] == "search_passages"
            if answers["library"] != answers["indexed"]:
                counts["changedRequests"] += 1
                counts["changedSearches"] += r["tool"] == "search_passages"
                counts["changedOriginalSources"] += answers["library"].get("sourceSHA256") != answers["indexed"].get(
                    "sourceSHA256"
                )
                changed.append(
                    {"callIndex": i, "tool": r["tool"], "query": r["arguments"].get("query"), "armReceipts": answers}
                )
        if not changed:
            counts["identicalCompleteTrajectories"] += 1
        comparisons.append(
            {
                "id": t["id"],
                "model": t["model"],
                "repeat": t["repeat"],
                "mode": actual,
                "calls": len(t["calls"]),
                "changed": changed,
            }
        )
    return {
        "serialReceiptSHA256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
        "scriptSHA256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "trials": comparisons,
        "byQuestion": dict(by),
        "azureRequests": 0,
        "modelCalls": 0,
        "method": "Replay the exact sequence of actual tool names and arguments against both surfaces. A "
        "source evidence hash covers all returned source objects. Native provider behavior is not rerun.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    d = run(a.library, a.receipt)
    a.output.write_text(json.dumps(d, indent=2) + "\n")
    print(d["byQuestion"])
