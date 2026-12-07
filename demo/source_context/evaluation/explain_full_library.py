"""Trace when each real agent acquired or cited the independently chosen lines in complete native files."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from audit_worksheet_citations import references
from measure_mixed_library import LIB, originals, read, write

HERE = Path(__file__).resolve().parents[1]
RECORDS = HERE.parents[1] / "records"
PANELS = {"full-library": "full-library", "indexed-mixed-library": "indexed-mixed-library"}


def lines(refs):
    return {(doc, n) for ref in refs for doc, a, b, _ in references(ref) for n in range(a, b + 1)}


def gold(cohort, mixed):
    if cohort == "gsa-new":
        return mixed, HERE / "public_rates/full_file_holdout/evaluation/gold.json"
    if cohort == "census-holdout":
        return LIB / "census", HERE / "public_census/holdout/evaluation/gold.json"
    return LIB / cohort, LIB / cohort / "evaluation/gold.json"


def run(panel, mixed):
    from hashlib import sha256

    path = RECORDS / ("local-context-" + PANELS[panel] + "-20261203.json")
    card = read(path)
    assert card["freeze"]["manifestSHA256"] == sha256((mixed / "provenance/library.json").read_bytes()).hexdigest()
    targets, cases = {}, {}
    for case, spec in card["freeze"]["selection"].items():
        origin, gs = gold(spec["cohort"], mixed)
        q = next(r for r in read(gs) if r["id"] == spec["id"])
        cases[case] = q
        targets[case] = originals(q, origin, mixed)
    rows = []
    stats = defaultdict(Counter)
    for t in card["trials"]:
        case, model, config = t["id"], t["model"], t["config"]
        need = targets[case]
        seen = set()
        acquired = {}
        steps = []
        first = False
        for n, action in enumerate(t["calls"], 1):
            before = set(seen)
            seen.update(lines(action.get("sources", [])))
            newly = [claim for claim, required in need.items() if claim not in acquired and required <= seen]
            acquired.update({c: n for c in newly})
            steps.append({"tool": action["tool"], "newSourceLines": len(seen - before), "newlyCompleteClaims": newly})
            if n == 1:
                first = bool(need and len(acquired) == len(need))
        cited = lines([t["answer"]]) & seen
        final = bool(need and len(acquired) == len(need))
        all_cited = bool(need) and all(value <= cited for value in need.values())
        row = {
            "id": case,
            "model": model,
            "method": config,
            "cohort": t["cohort"],
            "answerable": not cases[case]["unanswerable"],
            "requiredPositiveClaims": len(need),
            "openingHadAllListedEvidence": first,
            "finalHadAllListedEvidence": final,
            "allListedCited": all_cited,
            "firstCompleteCall": max(acquired.values()) if final else None,
            "canonicalEvidence": [{"id": k, "originalLines": sorted(v)} for k, v in need.items()],
            "fullySupported": t["pass"],
            "allFactsCorrect": all(c["correct"] for c in t["grade"]["claims"]),
            "calls": steps,
        }
        rows.append(row)
        bucket = stats[model, config]
        bucket["attempts"] += 1
        if not need:
            continue
        bucket["positiveQuestions"] += 1
        bucket["firstHadAll"] += first
        bucket["finalHadAll"] += final
        bucket["obtainedRemainderOnFollowup"] += final and not first
        bucket["allListedCited"] += all_cited
        bucket["passedDespiteMissingListedAlternative"] += bool(t["pass"] and not final)
        bucket["failedAfterAllListedVisible"] += bool(final and not t["pass"])
    analysis = {
        "primarySHA256": sha256(path.read_bytes()).hexdigest(),
        "interpretation": "Independent authors listed specific original evidence for each positive fact. Equivalent "
        "rows or sections can also support an answer. Obtaining every listed line, using every listed line, "
        "and a blind judgment of a fully correct supported answer are distinct outcomes.",
        "byModel": {
            m: {config: dict(v) for (model, config), v in stats.items() if model == m}
            for m in sorted({k[0] for k in stats})
        },
        "trials": rows,
    }
    write(RECORDS / ("local-context-" + panel + "-evidence-20261203.json"), analysis)
    print(json.dumps(analysis["byModel"], indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    p.add_argument("--complete-library", required=True, type=Path)
    args = p.parse_args()
    run(args.panel, args.complete_library)
