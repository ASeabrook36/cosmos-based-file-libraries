"""Recheck original theatre answer citations under one explicit physical worksheet-line rule."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DOC = "attendance.xlsx.md"
CITE = re.compile(r"(?P<file>[\w.\-]+\.md):L(?P<start>\d+)(?:[-–]L?(?P<end>\d+))?")
SHORT = re.compile(r"\s*[,;]\s*L(?P<start>\d+)(?:[-–]L?(?P<end>\d+))?")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def citations(answer):
    result = []
    for full in CITE.finditer(answer):
        matched = full
        while matched:
            first = int(matched["start"])
            last = int(matched["end"] or first)
            result.append((full["file"], first, last))
            matched = SHORT.match(answer, matched.end())
    # Each printed L-range must be accounted for, including repeated same-file shorthand.
    starts = re.findall(r"(?<![-–\w])L\d+|(?<=:)L\d+", answer)
    assert len(result) == len(starts), (answer, result)
    return result


def require_lines(q, frozen, sheet, grid):
    if frozen["unanswerable"]:
        assert not q["required"] and grid["headerRows"] == [3, 4]
        listed = {}
        for rectangle in sheet.merged_cells.ranges:
            parent = sheet.cell(rectangle.min_row, rectangle.min_col)
            if parent.value == "Tickets sold on date":
                assert rectangle.min_row == rectangle.max_row == 3
                for col in range(rectangle.min_col, rectangle.max_col + 1):
                    leaf = sheet.cell(4, col)
                    listed[leaf.coordinate] = leaf.value
        requested = re.findall(r"[A-Za-z]+ \d{1,2}, \d{4}", q["question"])
        assert listed and len(requested) == 1 and requested[0] not in listed.values()
        return {3, 4}, []
    fact_rows = set()
    coords = []
    for value in q["required"]:
        c = sheet[value]
        assert c.value is not None and sheet[f"A{c.row}"].value == "Coral Arcade"
        refs = []
        for h in range(grid["headerRows"][0], grid["headerRows"][1] + 1):
            address = f"{c.column_letter}{h}"
            merge = [m for m in sheet.merged_cells.ranges if address in m]
            assert len(merge) < 2
            anchor = str(merge[0]) if merge else address
            if anchor not in refs:
                refs.append(anchor)
            assert sheet[anchor.split(":")[0]].value is not None
            fact_rows.add(sheet[anchor.split(":")[0]].row)
        assert grid["columnPaths"][c.column_letter] == refs
        coords.append({"cell": c.coordinate, "nativeValue": c.value, "orderedHeaderRanges": refs})
        fact_rows.add(c.row)
    gold_lines = {
        line for claim in frozen["claims"] for ev in claim["evidence"] for line in range(ev["start"], ev["end"] + 1)
    }
    assert gold_lines == fact_rows
    return fact_rows, coords


def check(originals):
    native = HERE / "attendance.xlsx"
    original = HERE / "corpus" / DOC
    gold_file = HERE / "evaluation/gold.json"
    public_file = ROOT / "records/local-context-period-answers-20261203.json"
    public = json.loads(public_file.read_bytes())
    grid = json.loads((HERE / "provenance" / (DOC + ".grid.json")).read_bytes())
    doc_hash = sha(original.read_bytes())
    assert public["freeze"]["manifest"]["documents"] == {DOC: doc_hash}
    assert grid["workbookSHA256"] == sha(native.read_bytes()) and grid["sourceSHA256"] == doc_hash
    source = original.read_text().splitlines(keepends=True)
    gold = {q["id"]: q for q in json.loads(gold_file.read_bytes())}
    book = load_workbook(native, read_only=False, data_only=False)
    try:
        targets = {
            q["id"]: require_lines(q, gold[q["id"]], book[grid["worksheet"]], grid)
            for q in json.loads((HERE / "questions.json").read_bytes())
        }
    finally:
        book.close()
    totals = defaultdict(Counter)
    checked = []
    seen = set()
    for row in sorted(public["trials"], key=lambda t: (t["method"], t["id"])):
        case, arm, answer = row["id"], row["method"], row["answer"]
        assert row["repeat"] == 1 and (arm, case) not in seen
        seen.add((arm, case))
        private = originals / row["model"]
        stem = f"{case}-{arm}-1"
        statement = json.loads((private / "answers" / f"{stem}.json").read_bytes())
        run = private / "fixed-decisions" / stem
        prompt = (run / "input.txt").read_bytes()
        reader_receipt = json.loads((run / "receipt.json").read_bytes())
        assert reader_receipt == statement["receipt"] and reader_receipt["attempt"] == 1
        reply = (run / "reply-1.json").read_bytes()
        assert sha(reply) == reader_receipt["outputHash"] and json.loads(reply)["answer"] == answer
        assert sha(prompt) == reader_receipt["inputHash"]
        supplied = json.loads(prompt.split(b"\n", 1)[1])
        assert supplied["question"] == gold[case]["question"] == statement["question"]
        assert statement["answer"] == answer and statement["observations"][0]["result"] == supplied["evidence"]
        ranges, delivered = [], set()
        for s in supplied["evidence"]["sources"]:
            lo, hi = s["start_line"], s["end_line"]
            assert s["document"] == DOC and s["source_sha256"] == doc_hash and 1 <= lo <= hi <= len(source)
            assert s["text"] == "".join(source[lo - 1 : hi])
            assert s["citation"] == f"{DOC}:L{lo}-L{hi}"
            ranges.append(s["citation"])
            delivered.update(range(lo, hi + 1))
        assert ranges == row["sourceCitations"]
        explicit = citations(answer)
        assert explicit
        covered = set()
        for name, lo, hi in explicit:
            cited = set(range(lo, hi + 1))
            assert name == DOC and 1 <= lo <= hi and cited <= delivered, (case, arm, explicit, delivered)
            covered.update(cited)
        needed, physical = targets[case]
        factual = all(c["correct"] for c in row["grade"]["claims"]) and not row["grade"]["materialExtra"]
        assert {c["id"] for c in row["grade"]["claims"]} == {c["id"] for c in gold[case]["claims"]}
        complete = needed <= covered
        totals[arm].update(
            answers=1,
            originalFullySupported=int(row["pass"]),
            factuallyCorrect=int(factual),
            citationCoverage=int(complete),
            factualAndCitationCoverage=int(factual and complete),
        )
        checked.append(
            {
                "id": case,
                "method": arm,
                "originalFullySupported": row["pass"],
                "factuallyCorrect": factual,
                "exactCitationCoverage": complete,
                "factualAndCitationCoverage": factual and complete,
                "requiredLines": sorted(needed),
                "physicalFactCells": physical,
                "explicitCitations": [f"{name}:L{lo}-L{hi}" for name, lo, hi in explicit],
                "missingRequiredLines": sorted(needed - covered),
                "deliveredCitations": ranges,
                "answerSHA256": sha(answer.encode()),
                "inputSHA256": sha(prompt),
            }
        )
    assert len(seen) == 36 and all(t["answers"] == 12 for t in totals.values())
    return {
        "study": "Offline sensitivity to physical-source citation coverage on the 36 first theatre answers",
        "rule": "A factual pass uses the preserved claim-correctness and material-extra verdicts. "
        "A citation pass requires the answer's own explicit same-file ranges to cover the positive fact's "
        "original data row and ordered header rows, or both original header rows for an unavailable date. "
        "Same-file shorthand after an explicit range counts. The union includes only cited, delivered, "
        "byte-verified original lines. Extra packet hints supply no additional citation coverage.",
        "originalGradeRecordSHA256": sha(public_file.read_bytes()),
        "goldSHA256": sha(gold_file.read_bytes()),
        "sourceSHA256": doc_hash,
        "nativeWorkbookSHA256": sha(native.read_bytes()),
        "byArm": dict(totals),
        "trials": checked,
        "modelCalls": 0,
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    receipt = check(args.run)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(receipt["byArm"], indent=2))
