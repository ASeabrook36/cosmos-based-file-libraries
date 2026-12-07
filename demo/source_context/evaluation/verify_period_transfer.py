"""Check which native cells each date reader highlights on a fixed, separately authored box-office workbook."""

import argparse
import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from qualify_stored_worksheet_mcp import requests

from fli_demo.section_mcp import encoded
from fli_demo.worksheet_grid import project

HERE = Path(__file__).resolve().parents[1]
FIXTURE = HERE / "period_transfer"
INPUTS = {
    "attendance.xlsx": "67a2ba0ed32788957d227d7c62420abd94e2f12bedd561770e5971d78feb2f5a",
    "questions.json": "f4aa674038dba28e8a92c0058b62f02e9184fc42aa3bf14ffc77013e587dce4e",
}
ARMS = {
    "headers": ("worksheet_grid_mcp", ["--arm", "grid_paths"], None),
    "years": ("dated_worksheet_mcp", [], "valuesUnderNamedYears"),
    "calendarDates": ("precise_worksheet_dates_mcp", [], "valuesUnderRequestedDates"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_cells(packet, field, sheet):
    cells = set()
    for source in packet["sources"]:
        for item in source.get(field, ()):
            native = sheet[item["cell"]]
            assert native.coordinate not in cells and str(native.value) == item["value"]
            assert str(sheet[f"A{native.row}"].value) == item["rowLabel"]
            assert source["start_line"] <= native.row <= source["end_line"]
            anchors = []
            for n in (3, 4):
                address = sheet.cell(n, native.column).coordinate
                span = next((str(r) for r in sheet.merged_cells.ranges if address in r), address)
                if span not in anchors:
                    anchors.append(span)
            assert item["headerCells"] == anchors
            assert item["printedHeaders"] == [sheet[a.split(":")[0]].value for a in anchors]
            cells.add(native.coordinate)
    return cells


def qualify(target, reader_sha):
    assert all(digest((FIXTURE / name).read_bytes()) == frozen for name, frozen in INPUTS.items())
    mod = HERE.parents[1] / "src/fli_demo/precise_worksheet_dates_mcp.py"
    assert digest(mod.read_bytes()) == reader_sha
    questions = json.loads((FIXTURE / "questions.json").read_bytes())
    calls = [("search_passages", {"query": q["question"]}) for q in questions]
    source, profile = project(FIXTURE / "attendance.xlsx")
    corpus, provenance = target / "corpus", target / "provenance"
    corpus.mkdir()
    provenance.mkdir()
    (corpus / "attendance.xlsx.md").write_text(source)
    (provenance / "attendance.xlsx.md.grid.json").write_text(json.dumps(profile))
    study = {
        "inputs": INPUTS,
        "candidateSHA256": reader_sha,
        "readers": {},
        "scope": "Cell selection only, no model calls.",
    }
    original = []
    workbook = load_workbook(FIXTURE / "attendance.xlsx", data_only=False)
    try:
        for arm, (module, flags, key) in ARMS.items():
            config = {"command": sys.executable, "args": ["-m", "fli_demo." + module, "--corpus", str(corpus), *flags]}
            _, packets = requests(config, calls)
            summary, cases = Counter(), []
            for q, packet in zip(questions, packets, strict=True):
                bare = {**packet, "sources": [{k: v for k, v in s.items() if k != key} for s in packet["sources"]]}
                if key is None:
                    original.append(bare)
                assert bare == original[len(cases)]
                found = check_cells(packet, key, workbook.active)
                required, permitted = set(q["required"]), set(q["permitted"])
                extra, missed = sorted(found - permitted), sorted(required - found)
                clean = not extra and not missed
                summary["strictCases"] += clean
                summary["completePositiveCases"] += bool(required) and not missed
                summary["absentDateCasesWithoutHints"] += not required and not found
                summary["wrongDateSuggestions"] += len(extra)
                summary["missingRequestedCells"] += len(missed)
                summary["hintCells"] += len(found)
                summary["evidenceBytes"] += len(encoded(packet).encode())
                cases.append(
                    {"id": q["id"], "suggested": sorted(found), "missing": missed, "extra": extra, "strict": clean}
                )
            study["readers"][arm] = {"counts": dict(summary), "cases": cases}
    finally:
        workbook.close()
    return study


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reader-sha", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        result = qualify(Path(temp), a.reader_sha)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print({name: row["counts"] for name, row in result["readers"].items()})
