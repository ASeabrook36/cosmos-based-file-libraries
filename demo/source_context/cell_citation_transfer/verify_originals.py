"""Verify original workbook bytes, ordered headers, scoped missing dates and every citable line from raw Office XML."""

import argparse
import hashlib
import json
import posixpath
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REF = re.compile(r"([A-Z]+)([1-9]\d*)")
DECLARATION = re.compile(r"row headers in column ([A-Z]+) and column headers in rows (\d+) through (\d+)")
CELL = re.compile(r'([A-Z]+[1-9]\d*(?::[A-Z]+[1-9]\d*)?)=("(?:\\.|[^"\\])*")')
DATES = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}\b"
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def column_number(letter):
    value = 0
    for char in letter:
        value = value * 26 + ord(char) - ord("A") + 1
    return value


def address(ref):
    match = REF.fullmatch(ref)
    assert match, ref
    return column_number(match[1]), int(match[2])


def bounds(span):
    a, _, b = span.partition(":")
    return *address(a), *address(b or a)


def raw_sheet(book):
    with ZipFile(book) as archive:
        meta = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = meta.findall(f"{MAIN}sheets/{MAIN}sheet")
        assert len(sheets) == 1
        sheet = sheets[0]
        relationship = next(
            node
            for node in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
            if node.get("Id") == sheet.attrib[REL + "id"]
        )
        target = relationship.attrib["Target"]
        assert relationship.get("TargetMode") != "External"
        target = target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
        root = ET.fromstring(archive.read(target))
        cells = {}
        for cell in root.findall(f"{MAIN}sheetData/{MAIN}row/{MAIN}c"):
            assert cell.find(MAIN + "f") is None, "frozen ledgers contain literal observations and changes"
            v = cell.find(MAIN + "v")
            inline = cell.find(MAIN + "is")
            if v is not None:
                text = v.text
            elif inline is not None:
                text = "".join(n.text or "" for n in inline.iter(MAIN + "t"))
            else:
                continue
            assert text is not None and cell.attrib["r"] not in cells
            cells[cell.attrib["r"]] = text
        spans = [n.attrib["ref"] for n in root.findall(f"{MAIN}mergeCells/{MAIN}mergeCell")]
        return sheet.attrib["name"], cells, spans


def verify(folder):
    ev = folder / "evaluation"
    manifest, targets = load(ev / "manifest.json"), load(ev / "physical-targets.json")
    for name, key in [
        ("questions", "questionsSHA256"),
        ("gold", "goldSHA256"),
        ("physical-targets", "physicalTargetsSHA256"),
    ]:
        assert sha(ev / (name + ".json")) == manifest[key]
    gold = {q["id"]: q for q in load(ev / "gold.json")}
    questions = {q["id"]: q["question"] for q in load(ev / "questions.json")}
    assert questions == {k: q["question"] for k, q in gold.items()}
    assert targets["sourceSHA256"] == manifest["originalSHA256"]
    assert targets["documents"] == manifest["documents"]
    assert list(questions) == list(targets["questions"])
    checked, totals, cases = {}, Counter(), {}
    for book, digest in manifest["originalSHA256"].items():
        source = folder / "originals" / book
        doc = book + ".md"
        snapshot = folder / "corpus" / doc
        assert sha(source) == digest and sha(snapshot) == manifest["documents"][doc]
        sheet, cells, spans = raw_sheet(source)
        label, first, last = DECLARATION.search(cells["A1"]).groups()
        first, last = int(first), int(last)
        merges = {r.split(":")[0]: r for r in spans}
        reproduced = {}
        for cell, value in cells.items():
            _, n = address(cell)
            reproduced.setdefault(n, {})[merges.get(cell, cell)] = value
        lines = snapshot.read_text().splitlines()
        for n, line in enumerate(lines, 1):
            assert {coord: json.loads(v) for coord, v in CELL.findall(line)} == reproduced.get(n, {})
        assert max(reproduced) == len(lines)
        band = {ref: value for n, items in reproduced.items() if first <= n <= last for ref, value in items.items()}

        def header_path(column, band=band, first=first, last=last):
            path = []
            for row in range(first, last + 1):
                hits = [
                    (ref, text)
                    for ref, text in band.items()
                    if (b := bounds(ref))[0] <= column <= b[2] and b[1] <= row <= b[3]
                ]
                assert len(hits) == 1
                if not path or path[-1] != hits[0]:
                    path.append(hits[0])
            return path

        source_stats = Counter()
        for qid, item in targets["questions"].items():
            if item["workbook"] != book:
                continue
            assert (item["document"], item["sheet"]) == (doc, sheet)
            claims = gold[qid]["claims"]
            refs = []
            for claim, p in zip(claims, item["claims"], strict=True):
                assert claim["id"] == p["id"]
                if p.get("absentDate"):
                    absent = p["absentDate"]
                    assert absent in questions[qid]
                    assert absent not in {d for t in band.values() for d in DATES.findall(t)}
                    assert {a["anchor"]: a["text"] for a in p["headers"]} == band
                    assert p["lines"] == list(range(first, last + 1))
                    assert gold[qid]["unanswerable"] and claim["abstention"] and not claim["evidence"]
                    source_stats["absentDateControls"] += 1
                    refs.append({"claim": p["id"], "absentDate": absent, "availableHeaderRows": p["lines"]})
                else:
                    ref = p["cell"]
                    c, n = address(ref)
                    labelcell = f"{label}{n}"
                    assert p["rowLabel"] == {"anchor": labelcell, "text": cells[labelcell]}
                    assert cells[labelcell] in questions[qid]
                    assert p["value"] == cells[ref]
                    path = header_path(c)
                    assert path == [(x["anchor"], x["text"]) for x in p["headers"]]
                    rows = sorted({n, *(bounds(s)[1] for s, _ in path)})
                    assert p["lines"] == rows
                    assert claim["evidence"] == [
                        {"file": doc, "start": k, "end": k, "quote": lines[k - 1]} for k in rows
                    ]
                    assert not gold[qid]["unanswerable"]
                    source_stats["positiveFactCells"] += 1
                    source_stats["parentAndLeafAnchors"] += len(path)
                    refs.append(
                        {
                            "claim": p["id"],
                            "cell": ref,
                            "value": cells[ref],
                            "rowLabel": cells[labelcell],
                            "orderedHeaders": path,
                        }
                    )
            source_stats["questions"] += 1
            cases[qid] = refs
        source_stats["originalLiterals"] = len(cells)
        source_stats["literalSourceLines"] = len(lines)
        checked[book] = {
            "workbookSHA256": digest,
            "sourceSHA256": sha(snapshot),
            "sheet": sheet,
            "counts": dict(source_stats),
        }
        totals.update(source_stats)
    assert (
        len(checked) == 3
        and len(cases) == 18
        and totals["absentDateControls"] == 3
        and totals["positiveFactCells"] == 22
    )
    return {
        "verification": (
            "Original XLSX ZIP members decoded with the Python standard XML library. Every literal snapshot row, "
            "physical fact, row label, merged parent, leaf header, absence and source quotation checked."
        ),
        "authoringManifestSHA256": sha(ev / "manifest.json"),
        "workbooks": checked,
        "counts": dict(totals),
        "cases": cases,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--library", type=Path, default=HERE)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    record = verify(args.library)
    if args.output:
        args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(record["counts"], indent=2))
