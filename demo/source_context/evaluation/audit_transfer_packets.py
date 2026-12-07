"""Trace fixed-packet transfer outcomes to the original cells and headings that reached each reader."""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from explain_full_library import lines

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import digest, encode, load, save  # noqa: E402
from run_pilot import slug  # noqa: E402

PANELS = {
    "editions": ("indexed", "tabular"),
    "earlier-census": ("grid_paths", "dated_cells"),
    "period-answers": ("dated_cells", "precise_dates"),
}


def project(case, packet):
    visible = lines([s["citation"] for s in packet["sources"]])
    claims = {}
    for claim in case["claims"]:
        if claim.get("abstention"):
            continue
        refs = [f"{e['file']}:L{e['start']}-L{e['end']}" for e in claim["evidence"]]
        claims[claim["id"]] = {"required": refs, "visible": lines(refs) <= visible}
    return {
        "positiveClaims": claims,
        "allListedEvidence": all(v["visible"] for v in claims.values()) if claims else None,
        "sourceLines": len(visible),
        "citations": [s["citation"] for s in packet["sources"]],
        "boundValues": [
            {"source": s["citation"], **v}
            for s in packet["sources"]
            for field in ("valuesUnderNamedYears", "valuesUnderRequestedDates")
            for v in s.get(field, [])
        ],
    }


def audit(panel, card_file, study, run):
    record = load(card_file)
    questions = {q["id"]: q for q in load(study / "evaluation/gold.json")}
    assert record["freeze"]["manifest"]["goldSHA256"] == digest((study / "evaluation/gold.json").read_bytes())
    alternate = card_file.with_name(card_file.name.replace("-20261203", "-contiguous-20261203"))
    decisions = {}
    if alternate.is_file():
        adjusted = load(alternate)
        assert adjusted["primarySHA256"] == digest(card_file.read_bytes())
        decisions = {(r["model"], r["id"], r["arm"], r["repeat"]): r for r in adjusted["trials"]}
    elif panel != "period-answers":
        raise FileNotFoundError(alternate)
    by_case = defaultdict(dict)
    seen = {}
    source_rows = {}
    results = []
    aggregate = defaultdict(Counter)
    previous, current = PANELS[panel]
    for t in record["trials"]:
        model, key, method, rep = t["model"], t["id"], t["method"], t["repeat"]
        path = run / model / "fixed-decisions" / slug((key, method, rep)) / "input.txt"
        body = json.loads(path.read_text().rsplit("\n", 1)[-1])
        packet = body["evidence"]
        assert body["question"] == questions[key]["question"]
        digest_value = digest(encode(packet).encode())
        assert digest_value == record["freeze"]["packets"][method][key]
        if (key, method) not in seen:
            seen[key, method] = digest_value
            source_rows[key, method] = packet["sources"]
            by_case[key][method] = {**project(questions[key], packet), "packetSHA256": digest_value}
        assert seen[key, method] == digest_value
        evidence = by_case[key][method]
        assert t["sourceCitations"] == evidence["citations"]
        decision = decisions[model, key, method, rep] if decisions else t
        grade = decision.get("review", {}).get("grade", t["grade"])
        facts = all(c["correct"] for c in grade["claims"])
        cited = lines([t["answer"]]) & lines(evidence["citations"])
        required = [lines(c["required"]) for c in evidence["positiveClaims"].values()]
        all_cited = all(refs <= cited for refs in required) if required else None
        results.append(
            {
                "model": model,
                "id": key,
                "method": method,
                "repeat": rep,
                "fullySupported": decision["pass"],
                "facts": facts,
                "allListedEvidenceCited": all_cited,
            }
        )
        counts = aggregate[model, method]
        counts["attempts"] += 1
        counts["fullySupported"] += decision["pass"]
        counts["allFacts"] += facts
        if required:
            counts["positiveAttempts"] += 1
            counts["completeListedEvidenceVisible"] += evidence["allListedEvidence"]
            counts["completeListedEvidenceCited"] += all_cited
        else:
            counts["absenceAttempts"] += 1
            counts["absenceFullySupported"] += decision["pass"]
    changed = []
    for key, methods in by_case.items():
        old, new = source_rows[key, previous], source_rows[key, current]
        if panel == "earlier-census":
            assert old == [{k: v for k, v in s.items() if k != "valuesUnderNamedYears"} for s in new]
        elif panel == "period-answers":
            assert [{k: v for k, v in s.items() if k != "valuesUnderNamedYears"} for s in old] == [
                {k: v for k, v in s.items() if k != "valuesUnderRequestedDates"} for s in new
            ]
        else:
            assert new[: len(old)] == old
        if methods[previous]["packetSHA256"] != methods[current]["packetSHA256"]:
            changed.append(key)
    for t in results:
        bucket = "changedOpening" if t["id"] in changed else "identicalOpening"
        stats = aggregate[t["model"], t["method"]]
        stats[bucket + "Attempts"] += 1
        stats[bucket + "Passes"] += t["fullySupported"]
    return {
        "study": panel,
        "scorecardSHA256": hashlib.sha256(card_file.read_bytes()).hexdigest(),
        "sensitivitySHA256": digest(alternate.read_bytes()) if decisions else None,
        "incrementCompared": [previous, current],
        "changedQuestionIDs": sorted(changed),
        "questionPackets": dict(sorted(by_case.items())),
        "byModel": {
            m: {a: dict(v) for (tier, a), v in aggregate.items() if tier == m}
            for m in sorted({k[0] for k in aggregate})
        },
        "answers": results,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    for field in ("source", "study", "run", "output"):
        p.add_argument("--" + field, type=Path, required=True)
    a = p.parse_args()
    report = audit(a.panel, a.source, a.study, a.run)
    save(a.output, report)
    print(a.panel, "changed opening on", report["changedQuestionIDs"])
