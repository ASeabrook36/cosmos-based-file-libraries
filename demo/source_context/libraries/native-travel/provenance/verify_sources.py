"""Replay the public workbook and Word benchmark against five pinned GSA originals."""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

from docx import Document
from lxml import etree
from openpyxl.utils.cell import get_column_letter

from fli_demo.native_source import import_library, load_map, sha
from fli_demo.native_source_audit import audit, verify

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def read(path):
    return json.loads(path.read_bytes())


def fetch_originals(directory, download):
    sources = read(HERE / "sources.json")
    directory.mkdir(parents=True, exist_ok=True)
    for name, meta in sources["files"].items():
        path = directory / name
        if not path.exists() and download:
            request = Request(meta["url"], headers={"User-Agent": "FileLibraryIndex source verification"})
            with urlopen(request, timeout=60) as response:
                data = response.read()
            verify(len(data) == meta["bytes"] and sha(data) == meta["sha256"], "GSA source bytes changed: " + name)
            with path.open("xb") as stream:
                stream.write(data)
        if not path.is_file():
            raise ValueError("Missing " + name + ". Use --download to fetch the five pinned public files.")
        verify(sha(path.read_bytes()) == meta["sha256"], "Original source digest differs: " + name)


def raw_cells(originals, selected):
    """Read raw worksheet XML and the shared strings rather than the production Excel reader."""
    cache, france, mileage, covered_years = {}, False, False, set()
    for name, rows in selected.items():
        if not name.endswith(".xlsx"):
            continue
        with ZipFile(originals / name) as package:
            strings = []
            shared = etree.fromstring(package.read("xl/sharedStrings.xml"))
            for item in shared.iter(SHEET + "si"):
                strings.append("".join(t.text or "" for t in item.iter(SHEET + "t")))
            # These particular pinned single-worksheet originals each contain sheet1.xml.
            with package.open("xl/worksheets/sheet1.xml") as stream:
                for _, row in etree.iterparse(stream, events=("end",), tag=SHEET + "row"):
                    n = int(row.get("r"))
                    values = {}
                    for cell in row.iterchildren(SHEET + "c"):
                        address = cell.get("r")
                        col = re.match(r"[A-Z]+", address).group()
                        raw = cell.findtext(SHEET + "v")
                        if cell.get("t") == "s":
                            raw = strings[int(raw)] if raw is not None else ""
                        elif cell.get("t") == "inlineStr":
                            raw = "".join(t.text or "" for t in cell.iter(SHEET + "t"))
                        values[col] = raw or ""
                    if n in rows:
                        cache[name, n] = values
                    if name.startswith("zip") and n > 1:
                        covered_years.add(values["G"])
                    france |= any("france" in v.casefold() for v in values.values())
                    if n in {1, 2}:
                        mileage |= any("mileage" in v.casefold() or "per mile" in v.casefold() for v in values.values())
                    row.clear()
                    while row.getprevious() is not None:
                        del row.getparent()[0]
    verify(not france and not mileage and covered_years == {"2026", "2027"}, "Absent-year/field/region scope changed")
    return cache


def audit_gold(originals):
    native = read(HERE / "native-key.json")
    gold = read(STUDY / "evaluation/gold.json")
    manifest = read(STUDY / "evaluation/manifest.json")
    verify(sha((STUDY / "evaluation/gold.json").read_bytes()) == manifest["goldSHA256"], "Frozen answers changed")
    verify(sha((STUDY / "evaluation/questions.json").read_bytes()) == manifest["questionsSHA256"], "Questions changed")
    coordinate_rows = {name: {1, 2, 3} for name in read(HERE / "sources.json")["files"]}
    for case in native:
        for fact in case["claims"]:
            for e in fact["coordinates"]:
                if e["file"].endswith(".xlsx"):
                    coordinate_rows[e["file"]].add(e["row"])
    raw = raw_cells(originals, coordinate_rows)
    word = Document(originals / "breakdown.docx")
    docs = {p.name: p.read_text().splitlines() for p in (STUDY / "corpus").glob("*.md")}
    for name in docs:
        verify(sha((STUDY / "corpus" / name).read_bytes()) == manifest["documents"][name], "Corpus bytes changed")
    checks = Counter()
    for case, key in zip(native, gold, strict=True):
        verify(case["id"] == key["id"] and case["question"] == key["question"], "Question-key mismatch")
        zip_id = re.search(r"\b[0-9]{5}\b", case["question"])
        for fact, target in zip(case["claims"], key["claims"], strict=True):
            verify(fact["fact"] == target["fact"], "Original answer text differs")
            checks["facts"] += 1
            for c, quote in zip(fact["coordinates"], target["evidence"], strict=True):
                verify(quote["start"] == quote["end"], "Expected one tabular source line")
                verify(docs[quote["file"]][quote["start"] - 1] == quote["quote"], "Quoted text differs")
                mapping = load_map(STUDY, quote["file"])
                if c["file"].endswith(".xlsx"):
                    line, row = quote["start"], c["row"]
                    ranges = [r for r in mapping["ranges"] if r[0] <= line <= r[1]]
                    verify(len(ranges) == 1 and ranges[0][2] + line - ranges[0][0] == row, "Wrong Excel row address")
                    if c["column"] is not None:
                        verify(ranges[0][3] <= c["column"] <= ranges[0][4], "Cell outside quoted row")
                    if row > 1 and c["file"].startswith("zip") and zip_id:
                        verify(raw[c["file"], row]["F"] == zip_id.group(), "ZIP mismatch in original worksheet")
                        verify(raw[c["file"], row]["G"] == "20" + c["file"][3:5], "Fiscal-year mismatch")
                else:
                    entry = next(v for v in mapping["lines"] if v["line"] == quote["start"])
                    if "paragraph" in c:
                        verify(entry["paragraph"] == c["paragraph"], "Wrong Word paragraph address")
                    else:
                        verify((entry["table"], entry["row"]) == (c["table"], c["row"]), "Wrong Word table row")
                checks["sourceSpans"] += 1
            if case["unanswerable"]:
                checks["abstentions"] += 1
                continue
            c = fact["coordinates"][-1]
            claim = fact["fact"]
            if c["file"].endswith(".xlsx"):
                v = raw[c["file"], c["row"]]
                value = v[get_column_letter(c["column"])] if c["column"] is not None else " ".join(v.values())
            else:
                value = word.tables[c["table"] - 1].cell(c["row"] - 1, c["column"] - 1).text
            money = re.findall(r"\$(\d+(?:\.\d+)?)", claim)
            if money:
                verify(len(money) == 1 and Decimal(value.strip("$")) == Decimal(money[0]), "Original amount differs")
                checks["moneyFacts"] += 1
            elif c.get("column") is None:
                date = re.search(r"[A-Za-z]+ \d{1,2}, \d{4}", claim)
                verify(date and date.group() in value, "Effective-date title differs")
            elif c["file"].startswith("zip"):
                verify(value + ", " + v["E"] in claim, "Destination/state differ")
            else:
                verify(value in claim, "Master season boundary differs")
    return dict(checks)


def replay(originals, full):
    checked = audit(originals, STUDY)
    verify(checked == read(HERE / "sample-audit.json"), "Published cell audit differs from frozen run")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "selected"
        import_library(originals, path, read(HERE / "selection.json"))
        for name in checked["snapshots"]:
            verify(
                (path / "corpus" / name).read_bytes() == (STUDY / "corpus" / name).read_bytes(),
                "Regenerated snapshot differs: " + name,
            )
            verify(load_map(path, name) == load_map(STUDY, name), "Regenerated coordinates differ: " + name)
        if full:
            entire = Path(temp) / "complete"
            import_library(originals, entire)
            current = audit(originals, entire)
            verify(current["snapshots"] == read(HERE / "full-audit.json")["snapshots"], "Full-source replay differs")
    return {"native": checked, "gold": audit_gold(originals), "fullRebuilt": full}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", required=True, type=Path)
    parser.add_argument("--download", action="store_true", help="Fetch absent originals from pinned GSA HTTPS URLs")
    parser.add_argument(
        "--full", action="store_true", help="Also reimport and audit both complete 42,358-row ZIP tables"
    )
    args = parser.parse_args()
    fetch_originals(args.originals, args.download)
    print(json.dumps(replay(args.originals, args.full), indent=2))


if __name__ == "__main__":
    main()
