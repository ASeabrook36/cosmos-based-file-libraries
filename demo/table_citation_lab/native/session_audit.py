"""Check independence of every answer and blind reviewer and retain per-run quota guard evidence."""

import argparse
from pathlib import Path

from demo.table_citation_lab.native.prepare import RECORD, read, save

CEILING = 90


def harvest_meters():
    checks = {}
    for panel in ("native", "sparse", "groups"):
        suffix = "" if panel == "native" else "-" + panel
        for tier in ("luna", "sol", "review"):
            if tier == "review":
                base = Path(f"/private/tmp/fli-native-citation{suffix}-review-20261206")
            else:
                base = Path(f"/private/tmp/fli-native-citation-answers-20261206{suffix}") / tier
            files = sorted((base / "meter").glob("*.json"))
            assert files, base
            readings = []
            for p in files:
                record = read(p)
                assert record["limitId"] == "codex" and record["spendControlReached"] is False
                windows = [w for w in [record["primary"], record.get("secondary")] if w is not None]
                readings.append({"checkedAtNs": int(p.stem), "windows": windows})
            checks[f"{panel}/{tier}"] = readings
    return checks


def audit(checks):
    threads = set()
    counts = {}
    for panel in ("native", "sparse", "groups"):
        at = RECORD if panel == "native" else RECORD / panel
        for tier in ("luna", "sol", "review"):
            if tier == "review":
                records = read(at / "reviews.json")["reviews"]
            else:
                records = read(at / tier / "answers.json")
            receipts = [r["receipt"] for r in records]
            for r in receipts:
                assert r["thread"] and r["thread"] not in threads
                threads.add(r["thread"])
            key = f"{panel}/{tier}"
            attempts = sum(len(r["attempts"]) for r in receipts)
            meters = checks[key]
            assert len(meters) >= attempts
            used = [w["usedPercent"] for m in meters for w in m["windows"]]
            assert max(used) < CEILING
            counts[key] = {
                "sessions": len(records),
                "attempts": attempts,
                "includedQuotaChecks": len(meters),
                "smallestReportedUsedPercent": min(used),
                "largestReportedUsedPercent": max(used),
            }
    return {"quotaGuardUsedPercent": CEILING, "uniqueSessions": len(threads), "runs": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-work", action="store_true")
    args = parser.parse_args()
    evidence = RECORD / "quota-readings.json"
    if args.from_work:
        readings = harvest_meters()
        if evidence.exists():
            assert read(evidence) == readings
        else:
            save(evidence, readings)
    result = audit(read(evidence))
    path = RECORD / "session-audit.json"
    if path.exists():
        assert read(path) == result
    else:
        save(path, result)
    print(result)
