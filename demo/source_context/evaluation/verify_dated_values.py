"""Qualify the worksheet reading aid against the original Excel values, merge geometry and independent targets."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from fli_demo.dated_worksheet_mcp import DatedWorksheetLibrary
from fli_demo.section_mcp import encoded
from fli_demo.worksheet_grid_mcp import WorksheetLibrary


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(root):
    def read(path):
        return json.loads(path.read_bytes())

    corpus = root / "corpus"
    original = WorksheetLibrary(corpus, "grid_paths")
    dated = DatedWorksheetLibrary(corpus)
    observations = read(root / "provenance/independent-gold-check.json")["observations"]
    traces = []
    counts = Counter()
    books = {}
    try:
        for doc, g in dated.grids.items():
            path = root / "originals" / g["workbook"]
            assert sha(path) == g["workbookSHA256"]
            books[doc] = load_workbook(path, read_only=False, data_only=False)
        for q in read(root / "evaluation/questions.json"):
            base = original.search(q["question"])
            result = dated.search(q["question"])
            assert base["sources"] == [
                {k: v for k, v in s.items() if k != "valuesUnderNamedYears"} for s in result["sources"]
            ]
            native = set()
            headers_checked = 0
            for row in result["sources"]:
                doc = row["document"]
                for item in row.get("valuesUnderNamedYears", []):
                    grid = dated.grids[doc]
                    sheet = books[doc][grid["worksheet"]]
                    cell = sheet[item["cell"]]
                    assert str(cell.value) == item["value"]
                    assert str(sheet[grid["keyColumn"] + str(cell.row)].value) == item["rowLabel"]
                    assert row["start_line"] <= cell.row <= row["end_line"]
                    anchors = []
                    top, bottom = grid["headerRows"]
                    for n in range(top, bottom + 1):
                        addr = get_column_letter(cell.column) + str(n)
                        parents = [str(m) for m in sheet.merged_cells.ranges if addr in m]
                        assert len(parents) <= 1
                        span = parents[0] if parents else addr
                        if span not in anchors and sheet[span.split(":")[0]].value is not None:
                            anchors.append(span)
                    assert anchors == item["headerCells"]
                    assert [str(sheet[k.split(":")[0]].value) for k in anchors] == item["printedHeaders"]
                    assert (doc, cell.coordinate) not in native
                    native.add((doc, cell.coordinate))
                    headers_checked += len(anchors)
            refs = {
                (obs["source"] + ".md", obs["cell"])
                for obs in observations
                if obs["id"].startswith(q["id"] + "C") and obs.get("cell")
            }
            traces.append(
                {
                    "id": q["id"],
                    "verifiedCells": sorted(native),
                    "expectedOriginalCells": sorted(refs),
                    "expectedCellsInReadingAid": sorted(native & refs),
                    "verifiedEnclosingHeaders": headers_checked,
                    "additionalUTF8Bytes": len(encoded(result).encode()) - len(encoded(base).encode()),
                }
            )
            counts["questions"] += 1
            counts["changedPackets"] += result != base
            counts["verifiedBindings"] += len(native)
            counts["verifiedEnclosingHeaders"] += headers_checked
            counts["listedTargetCells"] += len(refs)
            counts["listedTargetsInBinding"] += len(native & refs)
    finally:
        for book in books.values():
            book.close()
    return {
        "unchangedOriginalRowsAndLabels": True,
        "definitions": "Bindings are hints beside already-returned original evidence. Source coverage here counts "
        "only target cells in those hints. A correct answer can also use the regular row, header or release lines.",
        "counts": dict(counts),
        "questions": traces,
        "goldSHA256": sha(root / "evaluation/gold.json"),
        "readerSHA256": sha(Path(__file__).resolve().parents[3] / "src/fli_demo/dated_worksheet_mcp.py"),
        "azureSpendUSD": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    result = validate(a.library)
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["counts"])
