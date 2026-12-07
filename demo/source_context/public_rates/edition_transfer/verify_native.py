"""Recheck the frozen answer key directly against original Office XML and printed column definitions."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

HERE = Path(__file__).resolve().parent
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLUMNS = {
    "E01": "G",
    "E02": "G",
    "E03": "H",
    "E04": "G",
    "E05": "T",
    "E06": "P",
    "E07": "P",
    "E08": "H",
    "E11": "B",
    "E12": "G",
}


def read(path):
    return json.loads(path.read_bytes())


def xml_rows(path):
    with ZipFile(path) as xml:
        shared = etree.fromstring(xml.read("xl/sharedStrings.xml"))
        strings = [
            "".join(si.itertext()).strip()
            if not si.findall(X + "r")
            else "".join(t.text or "" for t in si.iter(X + "t"))
            for si in shared.iter(X + "si")
        ]
        with xml.open("xl/worksheets/sheet1.xml") as stream:
            for _, row in etree.iterparse(stream, events=("end",), tag=X + "row"):
                cells = {}
                for cell in row.findall(X + "c"):
                    coordinate = cell.get("r")
                    value = cell.findtext(X + "v")
                    if value is None:
                        continue
                    column = re.match(r"[A-Z]+", coordinate).group()
                    cells[column] = strings[int(value)] if cell.get("t") == "s" else value
                if cells:
                    yield int(row.get("r")), cells
                row.clear()
                while row.getprevious() is not None:
                    del row.getparent()[0]


def verify(originals, publication):
    gold = read(HERE / "evaluation/gold.json")
    observations = {r["fact"]: r for r in read(HERE / "provenance/native-targets.json")}
    expected = read(HERE / "provenance/originals.json")

    def digest(data):
        return hashlib.sha256(data).hexdigest()

    targets = defaultdict(set)
    for o in observations.values():
        for r in o["nativeRows"]:
            targets[r["file"]].add(r["physicalRow"])
    coordinates, postal, destinations, counts = {}, {}, {}, {}
    for name, spec in expected.items():
        assert digest((originals / name).read_bytes()) == spec["sha256"]
        keys = defaultdict(list)
        places = defaultdict(list)
        total = 0
        for n, cells in xml_rows(originals / name):
            total += 1
            if n <= 2 or n in targets[name]:
                coordinates[name, n] = cells
            if name.startswith("zip") and n > 1:
                keys[cells["F"]].append(n)
            if name.startswith("rates") and n > 3 and "B" in cells and "C" in cells:
                places[cells["C"], cells["B"]].append(n)
        postal[name], destinations[name], counts[name] = keys, places, total
    verified = []
    negative = []
    for q in gold:
        key = q["id"]
        if q["unanswerable"]:
            if key == "E09":
                voucher = re.search(r"\b\d{5}\b", q["question"]).group()
                assert voucher in postal["zip22.xlsx"]
                assert all(
                    "voucher" not in v.lower()
                    for name in expected
                    for v in coordinates[name, 1 if name.startswith("zip") else 2].values()
                )
            elif key == "E10":
                assert all("tax" not in v.lower() for v in coordinates["rates22.xlsx", 2].values())
            else:
                raise ValueError("Unexpected absence control")
            negative.append(key)
            continue
        matched = defaultdict(set)
        for claim in q["claims"]:
            description = claim["fact"]
            o = observations[description]
            for record in o["nativeRows"]:
                name, n = record["file"], record["physicalRow"]
                data = coordinates[name, n]
                col = COLUMNS[key]
                header_row = 1 if name.startswith("zip") else 2
                header = "Workbook title" if key == "E11" else coordinates[name, header_row][col]
                value = data[col]
                if key == "E11":
                    assert (
                        value == "FY2022 Per Diem Rates - Effective October 1, 2021"
                        and "October 1, 2021" in description
                    )
                else:
                    amount = re.search(r"\b(\d+) dollars\b", description).group(1)
                    assert int(value) == int(amount)
                    if name.startswith("zip"):
                        assert data["G"] == "20" + name[3:5] and data["F"] in description
                        assert header in {"Meals", "Jun", "Oct"}
                    elif key == "E03":
                        assert "M&IE" in header and data["C"] in description and data["B"] in description
                    else:
                        assert "Lodging" in header
                    if key in {"E02", "E12"}:
                        assert data["E"] in description and data["F"] in description
                for e in claim["evidence"]:
                    snapshot = publication / "corpus" / e["file"]
                    assert "\n".join(snapshot.read_text().splitlines()[e["start"] - 1 : e["end"]]) == e["quote"]
                verified.append(
                    {
                        "claim": claim["id"],
                        "workbook": name,
                        "valueCell": col + str(n),
                        "value": value,
                        "column": header,
                    }
                )
                matched[name].add(n)
        if key in {"E05", "E06", "E07", "E08"}:
            identifier = re.search(r"\b\d{5}\b", q["question"]).group()
            assert all(set(postal[f][identifier]) == native for f, native in matched.items())
        if key == "E04":
            all_matches = {
                n for (city, _), ns in destinations["rates22.xlsx"].items() if city == "Rochester" for n in ns
            }
            assert all_matches == matched["rates22.xlsx"]
        if key == "E12":
            n = next(iter(matched["rates21.xlsx"]))
            row = coordinates["rates21.xlsx", n]
            assert set(destinations["rates21.xlsx"][row["C"], row["B"]]) == matched["rates21.xlsx"]
    assert len(verified) == 15 and len(negative) == 2
    return {
        "workbookSHA256": {f: spec["sha256"] for f, spec in expected.items()},
        "rowsWithValues": counts,
        "questions": len(gold),
        "verifiedPositiveFacts": verified,
        "trueAbsences": negative,
        "goldSHA256": digest((HERE / "evaluation/gold.json").read_bytes()),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--originals", required=True, type=Path)
    ap.add_argument("--library", required=True, type=Path)
    a = ap.parse_args()
    report = verify(a.originals, a.library)
    target = HERE / "provenance/native-audit.json"
    if target.exists():
        assert read(target) == report
    else:
        target.write_text(json.dumps(report, indent=2) + "\n")
    print(report["questions"], "questions and", len(report["verifiedPositiveFacts"]), "native positive checks")
