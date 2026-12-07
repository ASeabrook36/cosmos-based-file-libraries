"""Audit the theatre answer facts, source hints and citations against the original worksheet."""

import argparse
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from openpyxl import load_workbook
from quota_cli import digest, encode, load, save
from run_pilot import citations, delivered_span, opaque

from fli_demo.citation_shorthand import expand_same_file
from fli_demo.dated_worksheet_mcp import DatedWorksheetLibrary
from fli_demo.precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from fli_demo.worksheet_grid_mcp import WorksheetLibrary

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "demo/source_context/period_transfer"
RESULT = ROOT / "records/local-context-period-answers-20261203.json"
ARM = ("plain", "dated_cells", "precise_dates")
MODEL = "gpt-6-luna"
# Independent source check of the captured texts found these two and only these two factual failures.
MISSES = {("P05", "dated_cells"): "increased by 318", ("P08", "plain"): "decrease of 55"}


def bindings(source):
    return source.get("valuesUnderNamedYears", source.get("valuesUnderRequestedDates", []))


def remove_hints(packet):
    return {
        **packet,
        "sources": [
            {k: v for k, v in s.items() if k not in {"valuesUnderNamedYears", "valuesUnderRequestedDates"}}
            for s in packet["sources"]
        ],
    }


def run(work):
    assert digest(RESULT.read_bytes()) == "4433f1b1ad964349c05160ef8da646861c1518c6b2a015b688cf509d48cfc3be"
    card = load(RESULT)
    questions = load(STUDY / "questions.json")
    scope = load(STUDY / "provenance/attendance.xlsx.md.grid.json")
    lines = (STUDY / "corpus/attendance.xlsx.md").read_bytes().decode().splitlines(keepends=True)
    book = load_workbook(STUDY / "attendance.xlsx", data_only=False)
    sheet = book["Attendance"]
    libraries = {
        "plain": WorksheetLibrary(STUDY / "corpus", "plain"),
        "dated_cells": DatedWorksheetLibrary(STUDY / "corpus"),
        "precise_dates": PreciseWorksheetLibrary(STUDY / "corpus"),
    }
    data = {}
    counts = {m: Counter() for m in ARM}
    seen = set()
    bycase = {}
    by_trial = {(t["id"], t["method"]): t for t in card["trials"]}
    assert len(by_trial) == len(card["trials"]) == 36
    for q in questions:
        qid = q["id"]
        row = {}
        for m, library in libraries.items():
            p = library.search(q["question"])
            assert digest(encode(p).encode()) == card["freeze"]["packets"][m][qid]
            t = by_trial[qid, m]
            assert t["model"] == MODEL and t["repeat"] == 1
            offered = []
            for s in p["sources"]:
                assert s["source_sha256"] == scope["sourceSHA256"] and s["text"] == "".join(
                    lines[s["start_line"] - 1 : s["end_line"]]
                )
                for h in bindings(s):
                    addr = h["cell"]
                    cell = sheet[addr]
                    assert (
                        h["value"] == str(cell.value)
                        and h["rowLabel"] == sheet.cell(cell.row, 1).value == "Coral Arcade"
                    )
                    assert h["headerCells"] == scope["columnPaths"][cell.column_letter]
                    assert h["printedHeaders"] == [str(sheet[a.split(":")[0]].value) for a in h["headerCells"]]
                    assert s["start_line"] <= cell.row <= s["end_line"]
                    offered.append(addr)
            assert len(offered) == len(set(offered))
            all_cited = citations(expand_same_file(t["answer"]))
            valid_refs = all(delivered_span(ref, p["sources"]) for ref in all_cited)
            covered = {n for f, a, b in all_cited for n in range(a, b + 1) if f == "attendance.xlsx.md"}
            manual = (qid, m) not in MISSES
            if not manual:
                assert MISSES[qid, m] in t["answer"]
            assert manual == all(c["correct"] for c in t["grade"]["claims"])
            full = bool(q["required"]) and {3, 4, 7} <= covered and valid_refs
            counts[m].update(
                answers=1,
                factuallyComplete=manual,
                fullySupported=t["pass"],
                missingDateControls=int(not q["required"]),
                correctMissingDateControls=int(not q["required"] and manual),
                positiveRowsWithHeadersCited=int(full),
                factuallyCorrectPositiveWithCitedHeadersAndRow=int(manual and full),
                positiveQuestions=int(bool(q["required"])),
                hintEntries=len(offered),
                hintsOutsidePermittedCoordinates=len(set(offered) - set(q["permitted"])),
                requiredHintCoordinatesDelivered=len(set(q["required"]) & set(offered)),
            )
            row[m] = {
                "factuallyComplete": manual,
                "strict": t["pass"],
                "allPositiveRowAndHeaderLinesCited": full if q["required"] else None,
                "offeredCells": offered,
                "strictAdjudication": t["adjudicated"],
            }
            data[qid, m] = p
            seen.add((qid, m))
        assert remove_hints(data[qid, "dated_cells"]) == remove_hints(data[qid, "precise_dates"])
        bycase[qid] = row
    for lib in libraries.values():
        lib.db.close()
    book.close()
    out = {
        "scorecardSHA256": digest(RESULT.read_bytes()),
        "methodOrder": list(ARM),
        "perCondition": {k: dict(v) for k, v in counts.items()},
        "all12YearAndPrecisePacketsIdenticalAfterRemovingCellHints": True,
        "caseResults": bycase,
        "explicitCitationCheck": (
            "Positive cases need original lines 3, 4, and 7 in the cited ranges. "
            "A comma-separated same-file range inherits its preceding filename."
        ),
        "sourceCellAudit": (
            "All offered numbers, coordinates and complete ordered header paths were "
            "verified against the independently opened original workbook."
        ),
        "newProviderCallsForAudit": 0,
        "azureCalls": 0,
    }
    if work is not None:
        root = work / MODEL
        assert load(work / "freeze.json") == card["freeze"]
        assert set(map(tuple, load(work / "scheduled-jobs.json"))) == {(q, m, 1) for q, m in seen}
        differences = {}
        judge_inputs = {}
        for q, m in sorted(seen):
            trial = by_trial[q, m]
            job = f"{q}-{m}-1"
            a = load(root / "answers" / (job + ".json"))
            assert trial["answer"] == a["answer"] and a["observations"] == [{"result": data[q, m]}]
            folder = root / "reviews" / opaque((q, m, 1))
            statuses = []
            for g in sorted(folder.glob("grade-*.json")):
                grade = load(g)
                statuses.append([c["supported"] and c["correct"] for c in grade["claims"]])
            assert len(statuses) == 2 + int(trial["adjudicated"])
            if q == "P04" and m != "plain":
                j = load_judge_prompt(folder / "judge-1/input.txt")
                assert set(j) == {"answer", "claims", "deliveredSources", "question", "unanswerable"}
                judge_inputs[m] = digest(encode(j["deliveredSources"]).encode())
            if trial["adjudicated"] or q == "P04" and m == "precise_dates":
                differences[job] = statuses
        assert len(set(judge_inputs.values())) == 1
        events = sorted(f.stat().st_mtime for f in root.rglob("events-*.jsonl"))
        cutoff = datetime.fromisoformat(card["freeze"]["deadlineUTC"])
        assert events and datetime.fromtimestamp(events[-1], UTC) < cutoff
        out["privateReceipts"] = {
            "freezeSHA256": digest((work / "freeze.json").read_bytes()),
            "jobOrderSHA256": digest((work / "scheduled-jobs.json").read_bytes()),
            "sourceOnlyP04ReviewerPacketSHA256": next(iter(judge_inputs.values())),
            "reviewerThenAdjudicatorClaimPasses": differences,
            "attemptedAndSuccessful": card["receiptVerification"][MODEL],
            "firstEventFileCompletedUTC": datetime.fromtimestamp(events[0], UTC).isoformat(),
            "lastEventFileCompletedUTC": datetime.fromtimestamp(events[-1], UTC).isoformat(),
            "accountMeterStart": load(root / "quota-start.json"),
            "accountMeterAfterAllReviews": load(root / "quota-last.json"),
            "perLaunchMeterLimit": 70,
            "physicalProviderEvents": len(events),
        }
    return out


def load_judge_prompt(path):
    import json

    return json.loads(path.read_text().rsplit("\n", 1)[1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, help="Optional private raw receipts from the completed frozen run")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    save(a.output, run(a.work))
