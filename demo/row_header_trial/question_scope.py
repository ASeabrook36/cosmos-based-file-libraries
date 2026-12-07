"""Blind sensitivity check for gold facts that asked more than the question, retaining the original verdicts."""

import sys
from collections import defaultdict

import grade
import prepare


def main():
    revisions = prepare.read(prepare.RECORD / "question-only-facts.json")
    base, _, links = grade.load_cases()
    cases, grouped, selected = {}, defaultdict(set), {}
    for key, (before, used, invalid) in links.items():
        _, qid, _ = key
        if qid not in revisions:
            continue
        updated = dict(base[before])
        updated.pop("caseId")
        updated["facts"] = revisions[qid]["facts"]
        updated["referenceAnswer"] = " ".join(updated["facts"])
        uid = grade.prior.idhash(updated)[:16]
        cases[uid] = dict(caseId=uid, **updated)
        grouped[qid].add(uid)
        selected[key] = (uid, used, invalid)
    grade.load_cases = lambda: (cases, grouped, selected)
    grade.RECORD = prepare.RECORD / "question-only"
    if "--work" not in sys.argv:
        sys.argv.extend(["--work", "/private/tmp/fli-row-header-question-scope-20261206"])
    grade.RECORD.mkdir(exist_ok=True)
    grade.main()
    checked = prepare.read(grade.RECORD / "reviews.json")["rows"]
    keyed = {(v["id"], v["tier"], v["arm"]): v for v in checked}
    original = prepare.read(prepare.RECORD / "reviews.json")["rows"]
    merged = [keyed.get((v["id"], v["tier"], v["arm"]), v) for v in original]
    counts = {}
    for tier in grade.run_answers.MODELS:
        counts[tier] = {}
        for arm in grade.run_answers.ARMS:
            rows = [v for v in merged if v["tier"] == tier and v["arm"] == arm]
            counts[tier][arm] = {
                "correct": sum(v["correct"] for v in rows),
                "supported": sum(v["supported"] for v in rows),
                "n": len(rows),
            }
    summary = {
        "reviewedQuestions": sorted(revisions),
        "byModel": counts,
        "changedWholeAnswerFlags": [
            {
                "tier": a["tier"],
                "id": a["id"],
                "arm": a["arm"],
                "correct": [a["correct"], b["correct"]],
                "supported": [a["supported"], b["supported"]],
            }
            for a, b in zip(original, merged, strict=True)
            if (a["correct"], a["supported"]) != (b["correct"], b["supported"])
        ],
    }
    prepare.save(grade.RECORD / "summary.json", summary)
    print(counts)


if __name__ == "__main__":
    main()
