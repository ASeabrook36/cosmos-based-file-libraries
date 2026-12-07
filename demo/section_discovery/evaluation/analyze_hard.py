"""Compare configurations by question and inspect how evidence entered the answer."""

import argparse
from collections import Counter
from pathlib import Path

from build_replay import load_study
from paired_analysis import compare
from quota_cli import load, save


def evidence_state(row):
    required = list(row["coverage"].values())
    if not required:
        return "abstention"
    if any(f["listedSourceFirstDelivered"] is None for f in required):
        return "some listed evidence absent"
    if all(f["listedSourceFirstDelivered"]["opening"] for f in required):
        return "all listed evidence at opening"
    last = max((f["listedSourceFirstDelivered"] for f in required), key=lambda a: a["index"])
    return "all listed evidence after " + last["name"]


def analyze(scorecard, audit, passage_control=None):
    graded = load_study(scorecard, passage_control)
    reviewed = load(audit)
    assert reviewed["goldSHA256"] == graded["manifest"]["goldSHA256"]
    questions = {r["id"] for r in graded["questions"]}
    findings = [r for batch in reviewed["reviews"] for r in batch["questions"]]
    assert {r["id"] for r in findings} == questions
    exclusions = {r["id"] for r in findings if r["finding"] == "material"}
    rows = graded["trials"]
    arms = list(graded["byArm"])
    pairs = [("passages", "headings")] if "passages" in arms else []
    if "passage_only" in arms:
        pairs += [("passage_only", a) for a in ("passages", "headings", "descriptions")]
    if "descriptions" in arms:
        pairs.append(("passages", "descriptions"))
    if "linked_evidence" in arms:
        pairs.append(("global_evidence", "linked_evidence"))
    if "anchored_evidence" in arms:
        pairs += [("global_evidence", "anchored_evidence"), ("linked_evidence", "anchored_evidence")]
    answer = {"rubricAudit": findings, "materialFlags": sorted(exclusions), "comparisons": {}}
    for scope, subset in (("all", rows), ("excludingMaterialFlags", [r for r in rows if r["id"] not in exclusions])):
        results = {}
        answer["comparisons"][scope] = results
        if not subset:
            continue
        for left, right in pairs:
            effects = compare(subset, left, right, 5000)
            table = {r["id"]: [0, 0] for r in subset}
            for r in subset:
                if r["arm"] in (left, right):
                    table[r["id"]][int(r["arm"] == right)] += int(r["pass"])
            effects["passes"] = [sum(p[i] for p in table.values()) for i in (0, 1)]
            effects["denominatorPerArm"] = 2 * len(table)
            effects["changesByQuestion"] = {k: v for k, v in sorted(table.items()) if v[0] != v[1]}
            results[f"{left} vs {right}"] = effects
    states = {}
    for arm in arms:
        counts = {}
        for r in rows:
            if r["arm"] == arm:
                counts.setdefault(evidence_state(r), Counter()).update({"trials": 1, "pass": int(r["pass"])})
        states[arm] = counts
    answer["annotatedEvidenceAcquisition"] = states
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--passage-control", type=Path)
    options = parser.parse_args()
    save(options.output, analyze(options.scorecard, options.audit, options.passage_control))
