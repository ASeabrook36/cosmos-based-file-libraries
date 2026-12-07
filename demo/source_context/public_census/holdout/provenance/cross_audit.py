"""Recheck the frozen key using openpyxl, rational arithmetic, Census flat series and cited source bytes."""

import csv
import hashlib
import json
import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / "libraries/census"


def read(p):
    return json.loads(p.read_bytes())


def h(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def measure(record, field, year):
    if field.startswith("jul"):
        return Fraction(record["POPESTIMATE" + field[3:]])
    if field == "base":
        return Fraction(record["ESTIMATESBASE2020"])
    anchor = "ESTIMATESBASE2020" if field.startswith("cumulative") else f"POPESTIMATE{year - 1}"
    value = Fraction(record[f"POPESTIMATE{year}"]) - Fraction(record[anchor])
    return 100 * value / Fraction(record[anchor]) if field.endswith("pct") else value


def audit():
    evidence = read(HERE / "agency-checks.json")
    manifest = read(HERE.parent / "evaluation/manifest.json")
    gold = read(HERE.parent / "evaluation/gold.json")
    assert h(HERE.parent / "evaluation/gold.json") == manifest["goldSHA256"]
    assert h(HERE.parent / "evaluation/questions.json") == manifest["questionsSHA256"]
    assert h(HERE / "agency-checks.json") == manifest["nativeValidationSHA256"]
    csvs = {}
    for yr, sha in evidence["csvSHA256"].items():
        f = BASE / "validation" / f"NST-EST{yr}-ALLDATA.csv"
        assert h(f) == sha
        with f.open(encoding="utf-8-sig", newline="") as s:
            csvs[int(yr)] = list(csv.DictReader(s))
    books = {}
    for name, sign in evidence["nativeSHA256"].items():
        f = BASE / "originals" / name
        assert h(f) == sign
        wb = load_workbook(f, data_only=True, read_only=False)
        assert len(wb.worksheets) == 1
        books[name] = wb.active
    counts = Counter()
    observed = {}
    for rec in evidence["dataChecks"]:
        if "derived" in rec:
            assert int(rec["inputs"][1]) - int(rec["inputs"][0]) == int(rec["computed"])
            counts["signedTwoVintageDifferences"] += 1
            continue
        if "address" not in rec:
            continue
        sheet = books[rec["source"]]
        cell = sheet[rec["address"]]
        assert sheet.title == rec["sheet"]
        assert str(sheet.cell(cell.row, 1).value).lstrip(".") == rec["geography"]
        for k, v in rec["headers"].items():
            assert str(sheet[k].value) == v
        last = 5 if rec["kind"] == "chg" else 4
        actual = set()
        for row in range(3, last + 1):
            header = sheet.cell(row, cell.column)
            for merge in sheet.merged_cells.ranges:
                if header.coordinate in merge:
                    header = sheet.cell(merge.min_row, merge.min_col)
                    break
            actual.add(header.coordinate)
        assert actual == rec["headers"].keys()
        geography = rec["csvName"]
        year = rec["year"]
        m = rec["metric"]
        raw = next(r for r in csvs[year] if r["NAME"] == geography)
        assert raw["SUMLEV"] == rec["csvSUMLEV"]
        if cell.value == "(X)":
            assert m.startswith("rank_") and raw["SUMLEV"] == "010" and "Not applicable" in sheet["A65"].value
            counts["notApplicableWithNativeLegend"] += 1
            continue
        value = measure(raw, m.removeprefix("rank_"), year)
        if m.startswith("rank_"):
            peers = [
                r
                for r in csvs[year]
                if r["SUMLEV"] == raw["SUMLEV"] and not (r["SUMLEV"] == "040" and r["STATE"] == "72")
            ]
            assert len(peers) in {4, 51}
            value = Fraction(1 + sum(measure(r, m[5:], year) > value for r in peers))
            counts["recomputedPeerRankings"] += 1
        if cell.value == "-":
            assert "rounds to zero" in sheet["A64"].value and round(value, 1) == 0
            counts["dashRoundedToZero"] += 1
        else:
            assert abs(Fraction(str(cell.value)) - value) < Fraction(1, 10**7)
        assert abs(Fraction(rec["computed"]) - value) < Fraction(1, 10**20)
        observed.setdefault(rec["id"], []).append(value)
        counts["independentNumericCells"] += 1
    refs = 0
    for question in gold:
        for fact in question["claims"]:
            for span in fact["evidence"]:
                doc = BASE / "corpus" / span["file"]
                assert h(doc) == manifest["documents"][doc.name]
                quote = "\n".join(doc.read_text().splitlines()[span["start"] - 1 : span["end"]])
                assert quote == span["quote"]
                refs += 1
        if question["id"] == "CH08":
            assert "0.0%" in question["claims"][0]["fact"] and round(observed["CH08"][0], 1) == 0
        if question["id"] == "CH11":
            for sheet in books.values():
                hdr = " ".join(str(c.value).lower() for row in sheet.iter_rows(min_row=2, max_row=5) for c in row)
                assert not re.search(r"\bbirths?\b|\bdeaths?\b", hdr)
            assert csvs[2025][0]["BIRTHS2025"] and csvs[2025][0]["DEATHS2025"]
            counts["absentDimensions"] += 1
        if question["id"] == "CH12":
            wanted = next(r["NAME"] for r in csvs[2024] if r["SUMLEV"] == "030" and r["NAME"] in question["question"])
            for sheet in books.values():
                assert all(str(c.value).lstrip(".") != wanted for c in sheet["A"])
            counts["absentDimensions"] += 1
    for sheet in books.values():
        sheet.parent.close()
    return {
        "uniqueQuestions": len(gold),
        "requiredFacts": sum(len(q["claims"]) for q in gold),
        "verifiedQuotedRanges": refs,
        **dict(counts),
        "sourceWorkbookCount": len(books),
        "separateALLDATASeries": len(csvs),
        "goldSHA256": manifest["goldSHA256"],
        "method": "Separate openpyxl coordinate reader and exact fractional CSV calculations.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
