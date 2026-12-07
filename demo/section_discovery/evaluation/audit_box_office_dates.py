"""Derive question targets from physical workbook XML, then independently recount date hint selections."""

import argparse
import json
import re
from calendar import month_name
from collections import Counter
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from audit_prose_results import RECORDS, ROOT, sha

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FIXTURE = ROOT / "demo/source_context/period_transfer"
DAY = re.compile(r"\b(" + "|".join(month_name[1:]) + r") ([0-9]{1,2}), ([0-9]{4})\b")


def dates(text):
    return tuple(date(int(y), list(month_name).index(m), int(d)) for m, d, y in DAY.findall(text))


def original_columns(workbook):
    with ZipFile(workbook) as z:
        metadata = ET.fromstring(z.read("xl/workbook.xml"))
        (sheet,) = metadata.findall(NS + "sheets/" + NS + "sheet")
        # Follow the actual workbook relationship, including the target relative to the workbook part.
        rid = sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]
        relationships = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(rel.attrib["Target"] for rel in relationships if rel.attrib["Id"] == rid)
        path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        tree = ET.fromstring(z.read(path))
    values = {}
    for cell in tree.iter(NS + "c"):
        coord, kind = cell.attrib["r"], cell.attrib.get("t", "n")
        assert not cell.findall(NS + "f") and kind in ("inlineStr", "n")
        values[coord] = (
            "".join(t.text or "" for t in cell.iter(NS + "t")) if kind == "inlineStr" else cell.findtext(NS + "v")
        )
    assert sheet.attrib["name"] == "Attendance" and values["A12"] == "Publication date: October 2025"
    assert "column headers in rows 3 through 4" in values["A1"]
    (row,) = [n[1:] for n, v in values.items() if re.fullmatch(r"A[0-9]+", n) and v == "Coral Arcade"]
    originals = {}
    for coord, value in values.items():
        hit = re.fullmatch(r"([B-Z])" + row, coord)
        if not hit:
            continue
        col = hit[1]
        header = col + "3"
        for merge in tree.iter(NS + "mergeCell"):
            first, last = merge.attrib["ref"].split(":")
            if first.endswith("3") and last.endswith("3") and first[0] <= col <= last[0]:
                header = merge.attrib["ref"]
        physical = header.split(":")[0]
        group, leaf = values[physical], values[col + "4"]
        originals[coord] = {"value": value, "group": group, "leaf": leaf, "header": header}
    assert len(originals) == 14
    return originals


def expected(q, columns):
    assert "Coral Arcade" in q
    days = dates(q)
    assert 1 <= len(days) <= 2
    change = "change" in q
    if "year ending" in q:
        (end,) = days
        days = (end.replace(year=end.year - 1), end)
    required, permitted = set(), set()
    for cell, v in columns.items():
        if change:
            if not v["group"].startswith("Change, ") or dates(v["group"]) != days:
                continue
            assert v["leaf"] in ["Tickets", "Percent"]
            permitted.add(cell)
            if v["leaf"] == "Tickets":
                required.add(cell)
        elif v["group"] == "Tickets sold on date" and all(d in days for d in dates(v["leaf"])):
            assert len(dates(v["leaf"])) == 1
            required.add(cell)
            permitted.add(cell)
    return required, permitted


def answer_rubric(cases, columns):
    folder = FIXTURE / "evaluation"
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert sha(folder / "gold.json") == manifest["goldSHA256"]
    assert sha(folder / "questions.json") == manifest["questionsSHA256"]
    assert sha(FIXTURE / "attendance.xlsx") == manifest["originalSHA256"]
    source = FIXTURE / "corpus/attendance.xlsx.md"
    assert sha(source) == manifest["documents"][source.name]
    lines = source.read_text().splitlines()
    original_questions = {q["id"]: q["question"] for q in json.loads((FIXTURE / "questions.json").read_bytes())}
    asked = json.loads((folder / "questions.json").read_bytes())
    assert {q["id"]: q["question"] for q in asked} == original_questions
    positives = negatives = refs = 0
    for g in json.loads((folder / "gold.json").read_bytes()):
        assert g["question"] == original_questions[g["id"]]
        target = cases[g["id"]]["required"]
        assert g["unanswerable"] == (not target)
        if not target:
            (claim,) = g["claims"]
            assert claim["abstention"] and not claim["evidence"] and dates(claim["fact"]) == dates(g["question"])
            negatives += 1
            continue
        for cell, claim in zip(target, g["claims"], strict=True):
            v = columns[cell]
            text = claim["fact"]
            assert "Coral Arcade" in text
            assert re.search(r"([-+]?\d+) tickets\b", text)
            assert int(re.search(r"([-+]?\d+) tickets\b", text)[1]) == int(v["value"])
            assert dates(text) == (dates(v["group"]) or dates(v["leaf"]))
            assert set((e["start"], e["end"]) for e in claim["evidence"]) == {(3, 3), (4, 4), (7, 7)}
            for e in claim["evidence"]:
                assert e["file"] == source.name and e["quote"] == lines[e["start"] - 1]
                refs += 1
            assert f'{cell}="{v["value"]}"' in lines[6] and f'{v["header"]}="{v["group"]}"' in lines[2]
            assert f'{cell[:-1]}4="{v["leaf"]}"' in lines[3]
            positives += 1
    assert (positives, negatives, refs) == (10, 3, 30)
    return {
        "goldSHA256": manifest["goldSHA256"],
        "positiveClaimsAtNativeCoordinates": positives,
        "correctlyAbsentClaims": negatives,
        "exactEvidenceQuotes": refs,
    }


def verify():
    score = RECORDS / "local-context-precise-date-transfer-20261203.json"
    original = FIXTURE / "attendance.xlsx"
    frozen = json.loads(score.read_bytes())
    assert sha(original) == frozen["inputs"]["attendance.xlsx"]
    assert sha(FIXTURE / "questions.json") == frozen["inputs"]["questions.json"]
    columns = original_columns(original)
    cases = {}
    for entry in json.loads((FIXTURE / "questions.json").read_bytes()):
        required, permitted = expected(entry["question"], columns)
        assert sorted(required) == sorted(entry["required"])
        assert sorted(permitted) == sorted(entry["permitted"])
        assert entry["id"] not in cases
        cases[entry["id"]] = {
            "required": sorted(required),
            "permitted": sorted(permitted),
            "physicalValues": {k: columns[k] for k in sorted(permitted)},
        }
    assert len(cases) == 12
    results = {}
    for arm, measure in frozen["readers"].items():
        counts = Counter()
        ids = set()
        for run in measure["cases"]:
            qid = run["id"]
            assert qid not in ids
            ids.add(qid)
            case = cases[qid]
            required, permitted = set(case["required"]), set(case["permitted"])
            hints = set(run["suggested"])
            assert hints <= columns.keys() and len(hints) == len(run["suggested"])
            absent, extra = required - hints, hints - permitted
            assert sorted(absent) == run["missing"] and sorted(extra) == run["extra"]
            assert run["strict"] == (not absent and not extra)
            counts.update(
                {
                    "strictCases": int(run["strict"]),
                    "completePositiveCases": int(bool(required) and not absent),
                    "absentDateCasesWithoutHints": int(not required and not hints),
                    "wrongDateSuggestions": len(extra),
                    "missingRequestedCells": len(absent),
                    "hintCells": len(hints),
                    "requiredCellOccurrencesFound": len(required & hints),
                    "optionalSameIntervalCompanions": len((permitted - required) & hints),
                    "negativeControlsWithAnyHints": int(not required and bool(hints)),
                }
            )
        assert ids == cases.keys() and all(
            counts[k] == value for k, value in measure["counts"].items() if k != "evidenceBytes"
        )
        results[arm] = {**counts, "evidenceBytesFromRawPacketReplay": measure["counts"]["evidenceBytes"]}
    return {
        "workbookSHA256": sha(original),
        "questionManifestSHA256": sha(FIXTURE / "questions.json"),
        "verifiedReaderRecordSHA256": sha(score),
        "verifiedSheet": "Attendance",
        "nativeColumns": len(columns),
        "questions": cases,
        "perArm": results,
        "requiredCellOccurrences": sum(len(v["required"]) for v in cases.values()),
        "positiveQuestions": sum(bool(v["required"]) for v in cases.values()),
        "criterion": (
            "Each required ticket cell was highlighted and no out-of-period cell was highlighted. "
            "A percent for the same change interval is allowed. The full row is available in all three readers."
        ),
        "answerRubric": answer_rubric(cases, columns),
        "caseMix": (
            "One synthetic workbook, one venue row, nine answerable prompts and three absent dates. "
            "Cell highlighting is separate from answering accuracy."
        ),
        "modelCalls": 0,
        "azureRequests": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    result = verify()
    p.parse_args().output.write_text(json.dumps(result, indent=2) + "\n")
