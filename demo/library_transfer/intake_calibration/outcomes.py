"""Replay a source-probe choice against sealed human questions and actual answering receipts."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.intake_calibration.choose import ORDER

PANELS = {
    "u1": ("u1-base", "raw-u1", "u1-bundle", "u1-catalogue-ingest"),
    "u2": ("u2-base", "raw-u2", "u2-bundle", "u2-catalogue-ingest"),
    "unscoped": ("unscoped", "raw-unscoped", "bundle-unscoped", "catalogue-unscoped-ingest"),
    "primary": ("primary", "raw-primary", "bundle-dev", "catalogue-ingest"),
    "scoped-b": ("external-b-scoped", "raw-external-b-scoped", "bundle-scoped-b", "external-b-ingest"),
    "scoped-c": ("external-c-scoped", "raw-external-c-scoped", "bundle-scoped-c", "external-c-ingest"),
}


def intake_cost(path):
    calls = study.read(path / "usage.json")
    stats = {
        k: sum(c["usage"].get(k, 0) for c in calls) for k in ("input_tokens", "output_tokens", "cached_input_tokens")
    }
    return {
        "calls": len(calls),
        **stats,
        "modelSeconds": sum(c.get("modelMs", c.get("elapsedMs", 0)) for c in calls) / 1000,
    }


def cluster_keys(fixture, packets):
    by_question = {}
    candidates = fixture / "candidates.json"
    if candidates.exists():
        by_question = {q["id"]: q["sourceDocument"] for q in study.read(candidates)}
    meta = fixture / "provenance.json"
    files = study.read(meta).get("files", {}) if meta.exists() else {}
    gold = {q["id"]: q for q in study.read(fixture / "gold.json")}
    keys = {}
    for qid, row in packets.items():
        specified = [d for d, v in files.items() if row["question"].startswith("Source: " + v["title"] + ". ")]
        # Questions on a shared underlying file travel together when bootstrapped.
        docs = sorted({x["document"] for f in gold[qid]["facts"] for x in f["evidence"]})
        keys[qid] = by_question.get(qid) or (specified[0] if len(specified) == 1 else "|".join(docs) or qid)
    return keys


def run(panel):
    probe = study.RECORDS / ("probe-" + panel)
    choice = study.read(probe / "choice.json")
    base, raw, catalogue, ingest = PANELS[panel]
    intake = study.RECORDS / ingest
    assert choice["probeSHA256"] == study.filehash(probe / "probes.json")
    assert choice["ingestSHA256"] == study.filehash(intake / "records.json")
    assert choice["policySHA256"] == study.filehash(Path(__file__).with_name("choose.py"))
    stages = {k: base for k in ("flat", "nearby", "structure")}
    stages.update(raw_multiscale=raw, bundle900=catalogue)
    selected = choice["selected"]
    choicefile = study.filehash(probe / "choice.json")
    d, packets = study.verify_seal(study.root_for(base))
    fixture = study.ROOT / d["fixture"]
    costs, matched, hashes = defaultdict(list), defaultdict(dict), {}
    for stage in dict.fromkeys(stages.values()):
        p = study.root_for(stage)
        if not (p / "reviews.json").exists():
            continue
        s, views = study.verify_seal(p)
        assert s["fixture"] == d["fixture"] and set(views) == set(packets)
        assert all(views[q]["question"] == packets[q]["question"] for q in packets)
        review = study.read(p / "reviews.json")
        assert review["answersSHA256"] == study.filehash(p / "answers.json")
        hashes[stage] = {n: study.filehash(p / n) for n in ("freeze.json", "answers.json", "reviews.json")}
        natives = {(x["tier"], x["id"], x["arm"]): x for x in study.read(p / "answers.json")}
        for x in review["rows"]:
            m, i, t = x["arm"], x["id"], x["tier"]
            if stages.get(m) != stage:
                continue
            a = natives[t, i, m]
            assert "followupCalls" not in a
            matched[t, i][m] = {**x, "genre": views[i]["genre"]}
            costs[m].append(
                (a["usage"]["input_tokens"] + a["usage"]["output_tokens"], a["elapsedMs"] / 1000, views[i][m]["tokens"])
            )
    available = set(costs)
    assert all(set(group) == available for group in matched.values())
    if matched:
        assert len(matched) == len(packets) * len(d["models"])
    totals = {m: sum(group[m]["supported"] for group in matched.values()) for m in available}
    comparisons = {}
    if selected in available:
        groups = cluster_keys(fixture, packets)
        comparisons = {m: paired(matched, m, selected, groups) for m in available}
    return {
        "panel": panel,
        "selected": selected,
        "choiceSHA256": choicefile,
        "sourceProbeAccuracy": choice["scores"],
        "probeDocuments": choice["docs"],
        "verifiedProbes": choice["n"],
        "missing": sorted(set(ORDER) - available),
        "intake": {
            "probes": intake_cost(probe),
            "catalogue": intake_cost(intake),
            "additionalIndexCost": "All five local indexes and searching probes must also be charged.",
        },
        "nativeAttemptsPerAvailablePolicy": len(matched),
        "fullySupported": totals,
        "pairedAgainstSelected": comparisons,
        "hindsightBestSupported": max(totals.values()) if available == set(ORDER) else None,
        "resources": {
            m: {
                "meanTotalNativeTokens": mean(a for a, _, _ in v),
                "medianNativeSeconds": median(b for _, b, _ in v),
                "meanSourceTokens": mean(c for _, _, c in v),
            }
            for m, v in costs.items()
        },
        "nativeHashes": hashes,
    }


def main():
    import json

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", required=True, choices=PANELS)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    result = run(a.panel)
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    print(result["panel"], result["selected"], result["fullySupported"], "pending", result["missing"])


if __name__ == "__main__":
    main()
