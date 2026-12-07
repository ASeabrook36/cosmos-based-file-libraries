"""Describe choices and original source coverage in the sealed native Census cell-citation comparison."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from fli_demo.worksheet_cell_receipts import CellReceiptServer

STUDY = Path(__file__).resolve().parents[1]
ROOT = STUDY.parents[1]
sys.path.insert(0, str(STUDY.parent / "section_discovery/evaluation"))
from run_native_cell_choice import TEMPLATE as CHOICE_TEMPLATE  # noqa: E402
from run_native_cell_choice import replay as replay_choice  # noqa: E402
from run_native_cell_receipts import portable  # noqa: E402
from run_native_depth import normalize_citation_dashes  # noqa: E402
from run_pilot import citations  # noqa: E402
from score_pilot import verification_receipts  # noqa: E402


def read(p):
    return json.loads(p.read_bytes())


def cited_lines(answer):
    return {(doc, n) for doc, a, b in citations(normalize_citation_dashes(answer)) for n in range(a, b + 1)}


def coverage(rows, lines):
    return [
        c["id"]
        for c in rows
        if c.get("evidence")
        and not c.get("abstention")
        and all((e["file"], n) in lines for e in c["evidence"] for n in range(e["start"], e["end"] + 1))
    ]


def facts_correct(r):
    return bool(r["grade"]["claims"]) and all(c["correct"] for c in r["grade"]["claims"])


def analyze(record):
    rep = read(record)
    verify = replay_choice if rep["freeze"]["prompt"] == CHOICE_TEMPLATE else portable
    assert verify(rep) == rep["verifiedOriginalPackets"]
    root = STUDY / "public_census/holdout"
    gold = {q["id"]: q for q in read(root / "evaluation/gold.json")}
    targets = defaultdict(set)
    for x in read(root / "provenance/agency-checks.json")["dataChecks"]:
        if "address" in x:
            targets[x["id"]].add((x["source"], x["address"]))
    ordinary = {(r["id"], r["repeat"]): r for r in rep["trials"] if r["config"] == "ordinary"}
    costs = defaultdict(Counter)
    summary = Counter()
    strict_with = Counter()
    details = []
    for r in rep["trials"]:
        for c in r["review"]["receipts"]:
            costs[r["config"]].update(c["usage"])
        if r["config"] == "ordinary":
            continue
        qid = r["id"]
        previous = ordinary.get((qid, r["repeat"]))
        raw = coverage(gold[qid]["claims"], cited_lines(r["rawAnswer"]))
        displayed = coverage(gold[qid]["claims"], cited_lines(r["answer"]))
        assert set(raw) <= set(displayed)
        used = r["usedReceipts"]
        server = CellReceiptServer(STUDY / "libraries/census/corpus")
        address = {}
        for c in r["calls"]:
            try:
                packet = server.call(c["tool"], c["arguments"])
            except ValueError:
                assert c.get("localRejection")
                continue
            if "packetSHA256" in c and "cellCitations" in packet:
                for handle, (body, _) in server.bindings(packet).items():
                    coord = (body["workbook"], body["cell"][0])
                    assert handle not in address or coord == address[handle]
                    address[handle] = coord
        chosen = [
            {
                "handle": h,
                "workbook": address[h][0],
                "cell": address[h][1],
                "inPrespecifiedTargetCells": address[h] in targets[qid],
            }
            for h in used
        ]
        summary.update(
            explicitOccurrences=len(chosen),
            targetOccurrences=sum(c["inPrespecifiedTargetCells"] for c in chosen),
            newFullyCoveredAnnotatedFacts=len(set(displayed) - set(raw)),
            answersGainingAnnotatedCoverage=int(bool(set(displayed) - set(raw))),
            manualAnnotatedFacts=len(raw),
            displayedAnnotatedFacts=len(displayed),
        )
        adoption = "citedHandle" if used else "noHandle"
        strict_with[adoption + "Sessions"] += 1
        strict_with[adoption + "Strict"] += int(r["pass"])
        pair = None
        if previous:
            pair = "tie" if previous["pass"] == r["pass"] else "win" if r["pass"] else "loss"
            if pair != "tie":
                summary[pair + "BothFactuallyCorrect"] += int(facts_correct(previous) and facts_correct(r))
                summary[pair + "WithExplicitHandles"] += int(bool(used))
        details.append(
            {
                "id": qid,
                "repeat": r["repeat"],
                "strictPair": pair,
                "ordinaryStrict": previous["pass"] if previous else None,
                "receiptStrict": r["pass"],
                "ordinaryAllFacts": facts_correct(previous) if previous else None,
                "receiptAllFacts": facts_correct(r),
                "manualAnnotatedFacts": raw,
                "displayedAnnotatedFacts": displayed,
                "explicitlyCitedCells": chosen,
            }
        )
    return {
        "sourceRecord": record.name,
        "summary": dict(summary),
        "treatmentByObservedAdoption": dict(strict_with),
        "blindJudgeUsageByConfig": dict(costs),
        "receiptTrials": details,
        "interpretation": (
            "Target coordinates come from the independent, previously frozen agency-source key. Other original "
            "cells may also support an answer. Annotated coverage counts all required original lines of a "
            "non-abstention fact if they appear in the answer's citations anywhere. It is a mechanical diagnostic, "
            "separate from claim-level semantic grading. Adoption is the model's observed action."
        ),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, default=ROOT / "records/local-native-census-cell-receipts-20261203.json")
    p.add_argument("--output", type=Path)
    p.add_argument("--private-sessions", type=Path, help="Verify original blinded judge transcripts if available")
    a = p.parse_args()
    d = analyze(a.record)
    if a.private_sessions:
        checks = verification_receipts(a.private_sessions)
        matched = 0
        for trial in read(a.record)["trials"]:
            base = a.private_sessions / f"r{trial['repeat']}" / trial["config"] / trial["id"] / "judges"
            signed = [read(f) for f in base.rglob("receipt.json")]
            for witness in trial["review"]["receipts"]:
                assert sum(all(s[k] == v for k, v in witness.items()) for s in signed) == 1
                matched += 1
            if "rawReview" in trial:
                other = [read(f) for f in (base.parent / "raw-judges").rglob("receipt.json")]
                for witness in trial["rawReview"]["receipts"]:
                    assert sum(all(s[k] == v for k, v in witness.items()) for s in other) == 1
                    matched += 1
        d["privateJudgeVerification"] = {**checks, "linkedVerdicts": matched}
    if a.output:
        a.output.write_text(json.dumps(d, indent=2) + "\n")
    print(json.dumps({k: v for k, v in d.items() if k != "receiptTrials"}, indent=2))
