"""Cross-check every published Master cell and benchmark answer using native SpreadsheetML."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
BASE = Path(__file__).resolve().parent


def values(path):
    """Read the archived workbooks independently of openpyxl and the snapshot code."""
    with ZipFile(path) as book:
        workbook = ET.fromstring(book.read("xl/workbook.xml"))
        (sheet,) = workbook.findall(f"{NS}sheets/{NS}sheet")
        assert sheet.get("name") == "Master"
        assert workbook.find(f"{NS}workbookPr").get("date1904", "0") == "0"
        targets = {r.get("Id"): r.get("Target") for r in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))}
        sheetdata = ET.fromstring(book.read("xl/" + targets[sheet.get(f"{REL}id")]))
        shared = [
            "".join(t.text or "" for t in s.iter(f"{NS}t"))
            for s in ET.fromstring(book.read("xl/sharedStrings.xml")).findall(f"{NS}si")
        ]
        styles = ET.fromstring(book.read("xl/styles.xml"))
        formats = {f.get("numFmtId"): f.get("formatCode") for f in styles.findall(f"{NS}numFmts/{NS}numFmt")}
        xfs = list(styles.find(f"{NS}cellXfs"))
        cells, types = {}, Counter()
        for c in sheetdata.findall(f".//{NS}sheetData/{NS}row/{NS}c"):
            assert c.find(f"{NS}f") is None
            v = c.findtext(f"{NS}v")
            if v is None:
                assert c.find(f"{NS}is") is None
                continue
            pos, typ = c.get("r"), c.get("t", "n")
            if typ == "s":
                cells[pos] = shared[int(v)]
            else:
                assert typ == "n"
                fmt = formats.get(xfs[int(c.get("s", "0"))].get("numFmtId"), "")
                if fmt.replace("\\", "").lower() == "mmmm d":
                    cells[pos] = (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
                    typ = "excelDate"
                else:
                    cells[pos] = v
            types[typ] += 1
    return cells, types


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(base):
    sheets, counts = {}, {}
    for path in sorted((base / "originals").glob("*.xlsx")):
        md = base / "corpus" / (path.stem + ".md")
        provenance = json.loads((base / "provenance" / (path.stem + ".json")).read_text())
        cells, types = values(path)
        lines = md.read_text().splitlines()
        assert provenance["workbookSHA256"] == sha(path) and provenance["snapshotSHA256"] == sha(md)
        assert lines[0] == "# " + cells["B1"] and lines[1] == ""
        assert provenance["header"] == {"line": 3, "range": "A2:H2"}
        seen = {"B1"}
        bottom = provenance["data"]["lastRow"]
        assert len(lines) == bottom + 2 and lines[3] == "| " + " | ".join(["---"] * 8) + " |"
        for row in range(2, bottom + 1):
            printed = lines[(3 if row == 2 else row + 2) - 1]
            assert printed.startswith("| ") and printed.endswith(" |")
            row_values = printed[2:-2].split(" | ")
            assert len(row_values) == 8
            for column, value in zip("ABCDEFGH", row_values, strict=True):
                key = column + str(row)
                assert value == cells.get(key, ""), (path.name, key, value, cells.get(key))
                seen.add(key)
        assert all(not v.strip() for k, v in cells.items() if k not in seen)
        sheets[md.name] = cells
        counts[md.name] = {"dataRows": bottom - 2, "coordinatesChecked": len(seen), "xmlTypes": dict(types)}

    verified = missing = 0
    for q in json.loads((base / "evaluation/gold.json").read_text()):
        for claim in q["claims"]:
            if claim.get("abstention"):
                assert not claim["evidence"] and q["unanswerable"]
                missing += 1
                continue
            title, header, data = claim["evidence"]
            assert title["file"] == header["file"] == data["file"]
            assert title["start"] == title["end"] == 1 and header["start"] == header["end"] == 3
            assert data["start"] == data["end"] >= 5
            text = claim["fact"]
            column = "G" if "lodging" in text.lower() else "H"
            if column == "H":
                assert "meals and incidental" in text
            (amount,) = re.findall(r"\$(\d+)", text)
            cells = sheets[data["file"]]
            assert cells[column + str(data["start"] - 2)] == amount
            verified += 1
    return {"files": counts, "nativeAmountsVerified": verified, "unanswerableClaims": missing}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--study", type=Path, default=BASE)
    args = ap.parse_args()
    print(json.dumps(verify(args.study), indent=2))
