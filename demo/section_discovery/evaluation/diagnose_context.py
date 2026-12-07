"""Test source titles, table headers and edition rows on two failed source-only cases."""

import argparse
from pathlib import Path

from quota_cli import check_login, digest, load, save
from run_hard import BASE, GuardedPilot
from run_pilot import opaque, original_rows, slug
from score_pilot import verification_receipts

EXTRA = {
    "Q17": [
        ("hall-01.md", 1, 1, "Original document title identifies the two-evening terms as edition C."),
        ("hall-02.md", 1, 1, "Original document title identifies the five-evening terms as edition D."),
        ("hall-03.md", 1, 6, "The register and its column headings establish how to read each edition row."),
        ("hall-03.md", 9, 9, "Both deposits precede the mirror-landing exception named by the standing terms."),
    ],
    "Q18": [
        ("hall-03.md", 1, 8, "Add the register heading, column labels and adjacent C/D edition rows."),
        ("hall-04.md", 1, 3, "Original document and section titles identify the ML-2 provision."),
        ("hall-04.md", 9, 9, "Original section heading identifies the ML-3 change."),
        ("hall-05.md", 1, 3, "Original document and section titles identify the lost-token provision."),
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--freeze-only", action="store_true")
    args = parser.parse_args()
    args.corpus = BASE / "hard/corpus"
    args.questions = BASE / "hard/evaluation/questions.json"
    args.gold = BASE / "hard/evaluation/gold.json"
    args.descriptions = BASE / "hard/descriptions.json"
    args.seal, args.workers, args.followup_budget = "freeze.json", 4, 3
    pilot = GuardedPilot(args)
    baseline = load(args.baseline)
    previous = {(c["id"], c["repeat"]): c for c in baseline["sourceOnlyDiagnostics"] if c["id"] in EXTRA}
    assert len(previous) == 4 and not any(v["pass"] for v in previous.values())
    original_gold = {c["id"]: c for c in load(args.gold)}
    rows_by_case = {}
    for q, additions in EXTRA.items():
        rows = []
        for doc, start, end, reason in additions:
            body = (args.corpus / doc).read_bytes()
            assert digest(body) == baseline["manifest"]["documents"][doc]
            lines = body.decode().splitlines()
            rows.append(
                {"file": doc, "start": start, "end": end, "text": "\n".join(lines[start - 1 : end]), "reason": reason}
            )
        rows_by_case[q] = rows
    freeze = {
        "baselineSHA256": digest(args.baseline.read_bytes()),
        "runnerSHA256": digest(Path(__file__).read_bytes()),
        "goldSHA256": digest(args.gold.read_bytes()),
        "questionSHA256": digest(args.questions.read_bytes()),
        "newOriginalLines": rows_by_case,
        "decision": "Two source-only answers per case with the listed literal source ranges and identical grading.",
    }
    frozen = args.work / "freeze.json"
    if args.freeze_only:
        if frozen.exists() and load(frozen) != freeze:
            raise ValueError("This directory already contains a different frozen context plan")
        save(frozen, freeze)
        return
    if load(frozen) != freeze:
        raise ValueError("Freeze the identical plan before obtaining any answers")
    check_login()
    pilot.guard(True)
    # The source-only answerer reads only the original spans, without the rationale or grade labels.
    pilot.gold = {q: {"claims": [*original_gold[q]["claims"], {"evidence": rows}]} for q, rows in rows_by_case.items()}
    jobs = [(q, "source-context", i) for q in EXTRA for i in (1, 2)]
    pilot.parallel_map(pilot.oracle, jobs)
    pilot.gold = original_gold
    pilot.parallel_map(lambda j: pilot.grade(j, True), jobs)
    report = []
    for q, a, i in jobs:
        prior = previous[q, i]
        job = q, a, i
        item = load(args.work / "oracle" / (slug(job) + ".json"))
        sources = [s["citation"] for s in original_rows(item)]
        extra_refs = [f"{f}:L{lo}-L{hi}" for f, lo, hi, _ in EXTRA[q]]
        assert sources == prior["citationsSupplied"] + extra_refs
        grade = load(args.work / "oracle-reviews" / opaque(job) / "final.json")
        report.append(
            {
                "id": q,
                "repeat": i,
                "originalCitations": prior["citationsSupplied"],
                "originalPass": prior["pass"],
                "originalAnswer": prior["answer"],
                "contextCitations": sources,
                "answer": item["answer"],
                "pass": grade["pass"],
                "adjudicated": grade["adjudicated"],
                "grade": grade["grade"],
                "answerReceipt": item["decisions"][0],
            }
        )
    pilot.guard(True)
    save(
        args.output,
        {
            "method": "Post-hoc source-presentation diagnostic on two cases selected for failed original-source "
            "diagnostics. Fresh independent answers and identical blind grading. Added lines are researcher-selected. "
            "This does not measure how an automatic retriever identifies those rows.",
            "freeze": freeze,
            "cases": report,
            "providerReceipts": {
                d: verification_receipts(args.work / d) for d in ("oracle-decisions", "oracle-reviews")
            },
            "azureSpendUSD": 0,
        },
    )


if __name__ == "__main__":
    main()
