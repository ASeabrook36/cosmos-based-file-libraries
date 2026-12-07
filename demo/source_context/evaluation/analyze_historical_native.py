"""Trace how the historical-workbook agents obtained both duplicate rows and handled unavailable facts."""

import argparse
import json
from collections import Counter
from pathlib import Path

STUDY = Path(__file__).resolve().parents[1]
RECORDS = STUDY.parents[1] / "records"
FOCUS = ("E06", "E09", "E10")
DATA = {"zip23.xlsx.md:L30159-L30159", "zip23.xlsx.md:L30160-L30160"}


def read(path):
    return json.loads(path.read_bytes())


def successful(row):
    return bool(row["grade"]["claims"]) and all(x["correct"] for x in row["grade"]["claims"])


def run(report):
    d = read(report)
    old = read(RECORDS / "local-context-edition-transfer-20261203.json")
    sensitivity = read(RECORDS / "local-context-edition-transfer-contiguous-20261203.json")
    fixed = {(r["id"], r["model"], r["arm"], r["repeat"]): r["pass"] for r in sensitivity["trials"]}
    earlier = []
    for q in FOCUS:
        for model in d["freeze"]["models"]:
            for method, _, _ in old["freeze"]["methods"]:
                tests = [r for r in old["trials"] if (r["id"], r["model"], r["method"]) == (q, model, method)]
                earlier.append(
                    {
                        "id": q,
                        "model": model,
                        "method": method,
                        "attempts": len(tests),
                        "strictOriginal": sum(t["pass"] for t in tests),
                        "strictContinuous": sum(fixed[q, model, method, t["repeat"]] for t in tests),
                        "factualOriginal": sum(successful(t) for t in tests),
                        "materialExtraOriginal": sum(t["grade"]["materialExtra"] for t in tests),
                    }
                )
    focus = []
    delivery = {}
    for row in d["trials"]:
        q, model, mode = row["id"], row["model"], row["config"]
        name = model + "/" + mode
        counts = delivery.setdefault(name, Counter())
        goal = {line for c in row["calls"] for line in c.get("newTargetRows", [])}
        first = next((i for i, c in enumerate(row["calls"], 1) if c.get("targetEvidenceComplete")), None)
        if q not in ("E09", "E10"):
            counts["positiveQuestions"] += 1
            counts["completeOnOpening"] += int(first == 1)
            counts["completedThroughLaterCall"] += int(first is not None and first > 1)
            counts["missingTargetAtFinish"] += int(first is None)
        if q not in FOCUS:
            continue
        actions = []
        selecting = []
        arrived = set()
        for i, c in enumerate(row["calls"], 1):
            activity = c["tool"]
            if activity == "search_passages":
                activity = (
                    "verbatim_opening"
                    if i == 1 and row["openingVerbatim"]
                    else "repeated_verbatim_search"
                    if c["arguments"].get("query") == row["question"]
                    else "reformulated_search"
                )
            targets = sorted(DATA & set(c.get("newTargetRows", []))) if q == "E06" else []
            if targets:
                selecting.append({"step": i, "action": activity, "newCaseRows": targets})
            arrived.update(targets)
            action = {
                "step": i,
                "action": activity,
                "arguments": c["arguments"],
                "deliveredOriginal": "packetSHA256" in c,
                "newCaseRows": targets,
                "allGoldEvidencePresent": c.get("targetEvidenceComplete"),
            }
            if c.get("indexedRows"):
                action["automaticSelector"] = c["indexedRows"].get("kind")
            if c.get("exactMatch"):
                action["originalMatchCount"] = c["exactMatch"].get("matchedRows")
            actions.append(action)
        focus.append(
            {
                "id": q,
                "model": model,
                "config": mode,
                "answer": row["answer"],
                "pass": row["pass"],
                "allFacts": successful(row),
                "materialExtra": row["grade"]["materialExtra"],
                "judgeReason": row["grade"].get("reason"),
                "actionTrace": actions,
                "firstCompleteEvidenceCall": first,
                "firstCaseRowActions": selecting,
                "bothE06SourceRowsDelivered": DATA <= arrived if q == "E06" else None,
                "distinctAnnotatedLinesDelivered": len(goal),
            }
        )
    return {
        "sourceRecord": report.name,
        "byModelModeOriginalEvidence": dict(delivery),
        "focusedNativeAnswers": focus,
        "earlierSingleSearchCases": earlier,
        "scope": (
            "The earlier models saw fixed source packets from one verbatim search, two answers per condition; "
            "these native agents could choose four calls and have one attempt. The earlier indexed middle arm "
            "differs from the native optional library middle arm. Exact target coverage is separate from grading."
        ),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, default=RECORDS / "local-native-historical-gsa-mcp-20261203.json")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    result = run(a.record)
    if a.output:
        a.output.write_text(json.dumps(result, indent=2) + "\n")
    for r in result["focusedNativeAnswers"]:
        print(
            r["id"],
            r["model"],
            r["config"],
            r["pass"],
            r["allFacts"],
            r["materialExtra"],
            [s["action"] for s in r["firstCaseRowActions"]],
        )
