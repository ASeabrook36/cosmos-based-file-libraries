"""Pair the two disjoint numeric panels by question and cluster uncertainty by the original financial table."""

from collections import defaultdict
from statistics import mean

import study

from demo.library_transfer.analysis import paired


def summarize(label, rows, target, base):
    cluster = {}
    by_q = defaultdict(dict)
    for r in rows:
        key = (r["arm"], r["cap"])
        if key in [target, base]:
            q = r["id"]
            cluster[q] = r["document"]
            by_q["deterministic", q]["candidate" if key == target else "control"] = r
    assert all(len(p) == 2 for p in by_q.values())
    result = dict(
        cohort=label,
        candidate=dict(arm=target[0], cap=target[1]),
        control=dict(arm=base[0], cap=base[1]),
        questions=len(by_q),
        sourceTables=len(set(cluster.values())),
    )
    for metric in ("operandsAndRelevantLabels", "groundedRightNumeric"):
        contrasts = {
            q: {key: dict(genre=r["operation"], supported=r[metric]) for key, r in p.items()} for q, p in by_q.items()
        }
        result[metric] = paired(contrasts, "control", "candidate", cluster) | {
            "candidateTotal": sum(p["candidate"][metric] for p in by_q.values()),
            "controlTotal": sum(p["control"][metric] for p in by_q.values()),
        }
    result["meanSourceTokens"] = {k: mean(p[k]["tokens"] for p in by_q.values()) for k in ("candidate", "control")}
    return result


def run():
    all_rows = []
    hashes = {}
    for label, s in [("subtraction", "typed-table-subtraction"), ("relativeChange", "typed-table-percent")]:
        p = study.root_for(s) / "results.json"
        hashes[label] = study.filehash(p)
        all_rows.extend(dict(operation=label, **q) for q in study.read(p)["questions"])
    subtract = {r["document"] for r in all_rows if r["operation"] == "subtraction"}
    percent = {r["document"] for r in all_rows if r["operation"] == "relativeChange"}
    assert not subtract & percent
    results = []
    for label in ["subtraction", "relativeChange", "combined"]:
        rows = [r for r in all_rows if label == "combined" or r["operation"] == label]
        for cap in [160, 300, 900]:
            for base in ["flat", "nearby", "raw_multiscale", "whole_else_raw"]:
                results.append(summarize(label, rows, ("ranked_rows", cap), (base, cap)))
            results.append(summarize(label, rows, ("typed_cells", cap), ("ranked_rows", cap)))
        for base in ["flat", "whole_else_raw"]:
            results.append(summarize(label, rows, ("ranked_rows", 160), (base, 900)))
    study.write_once(
        study.RECORDS / "numeric-table-transfer.json",
        dict(
            hashes=hashes,
            contrasts=results,
            interpretation="The arithmetic check uses the same deterministic solver for all views. "
            "Source-only tokens include visible formatting and addresses. It does not measure native model answers, "
            "billing, extraction from PDF, or end-to-end agent time.",
        ),
    )
    for z in results:
        if z["candidate"] == {"arm": "ranked_rows", "cap": 160} and z["control"]["arm"] == "whole_else_raw":
            v = z["groundedRightNumeric"]
            print(
                z["cohort"],
                "vs table-first",
                z["control"]["cap"],
                v["candidateTotal"],
                v["controlTotal"],
                v["wins"],
                v["losses"],
                v["pairedClusterBootstrap95PP"],
            )


if __name__ == "__main__":
    run()
