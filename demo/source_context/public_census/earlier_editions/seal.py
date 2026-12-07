"""Verify Census case definitions against original worksheets, native XML and independent CSVs."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from cases import CASES
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter, range_boundaries

from fli_demo.worksheet_grid import project

FILES = {22: "NST-EST2022-POP.xlsx", 23: "NST-EST2023-CHG.xlsx"}
COLUMNS = {
    "base": "B",
    "population2020": "C",
    "population2021": "D",
    "population2022": "E",
    "population2023": "F",
    "rankPopulation2023": "K",
    "annualNumber": "L",
    "annualPercent": "M",
    "cumulativeNumber": "N",
    "cumulativePercent": "O",
    "rankAnnualNumber": "P",
    "rankAnnualPercent": "Q",
}
LABELS = {
    "base": "April 1, 2020 population estimates base",
    "annualNumber": "population change, July 2022–July 2023, in people",
    "annualPercent": "population change, July 2022–July 2023, in percent",
    "cumulativeNumber": "population change from the April 2020 base to July 2023, in people",
    "cumulativePercent": "population change from the April 2020 base to July 2023, in percent",
    "rankAnnualNumber": "national rank for July 2022–July 2023 change by number of residents",
    "rankAnnualPercent": "national rank for July 2022–July 2023 change by percentage",
    "rankPopulation2023": "national population rank on July 1, 2023",
    "release": "workbook release month and year",
}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    return sha(path.read_bytes())


def xml_sheet(path):
    with ZipFile(path) as z:
        strings = [
            "".join(t.text or "" for t in s.iter(NS + "t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))
        ]
        body = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        cells = {}
        for cell in body.iter(NS + "c"):
            assert cell.find(NS + "f") is None
            v = cell.findtext(NS + "v")
            if v is not None:
                cells[cell.get("r")] = strings[int(v)] if cell.get("t") == "s" else v
        merges = [m.attrib["ref"] for m in body.iter(NS + "mergeCell")]
        name = ET.fromstring(z.read("xl/workbook.xml")).find(".//" + NS + "sheet").get("name")
    return name, cells, merges


def header_chain(xml, col, first, last):
    _, cells, merges = xml
    index = column_index_from_string(col)
    result = {}
    for row in range(first, last + 1):
        address = col + str(row)
        for span in merges:
            left, top, right, bottom = range_boundaries(span)
            if left <= index <= right and top <= row <= bottom:
                address = get_column_letter(left) + str(top)
                break
        if address in cells:
            result[address] = " ".join(cells[address].split())
    return result


def check_semantics(field, headers):
    text = " ".join(headers.values()).lower().replace(" ", "")
    if field == "base":
        assert "april1,2020" in text and "estimatesbase" in text and "ranking" not in text
    elif field.startswith("population") or field.startswith("rankPopulation"):
        assert "populationestimate" in text and field[-4:] in text and ("ranking" in text) == field.startswith("rank")
    else:
        assert ("ranking" in text) == field.startswith("rank")
        if "cumulative" in field:
            assert "april1,2020tojuly1,2023" in text
        else:
            assert "july1,2022tojuly1,2023" in text
        assert ("percent" in text) == field.endswith("Percent")
        assert ("number" in text) == field.endswith("Number")


def csv_answer(rows, state, field):
    r = next(x for x in rows if x["NAME"] == state and x["SUMLEV"] == "040")

    def scalar(row, measure):
        if measure == "base":
            return int(row["ESTIMATESBASE2020"])
        if measure.startswith("population"):
            return int(row["POPESTIMATE" + measure[-4:]])
        before = int(row["ESTIMATESBASE2020" if measure.startswith("cumulative") else "POPESTIMATE2022"])
        after = int(row["POPESTIMATE2023"])
        return 100 * (after - before) / before if measure.endswith("Percent") else after - before

    if field.startswith("rank"):
        measure = field[4].lower() + field[5:]
        v = scalar(r, measure)
        states = [x for x in rows if x["SUMLEV"] == "040" and x["NAME"] != "Puerto Rico"]
        assert len(states) == 51
        return 1 + sum(scalar(x, measure) > v for x in states)
    return scalar(r, field)


def build(root, specs):
    data = {}
    docs = {}
    originals = {}
    csvs = {}
    public_sources = {}
    for yr, name in FILES.items():
        file = root / "originals" / name
        csvname = f"NST-EST20{yr}-ALLDATA.csv"
        cp = root / "validation" / csvname
        originals[name] = sha(file.read_bytes())
        csvs[csvname] = sha(cp.read_bytes())
        src = "https://www2.census.gov/programs-surveys/popest/"
        public_sources[name] = {"url": f"{src}tables/2020-20{yr}/state/totals/{name}", "sha256": originals[name]}
        public_sources[csvname] = {"url": f"{src}datasets/2020-20{yr}/state/totals/{csvname}", "sha256": csvs[csvname]}
        projected, g = project(file)
        name_md = name + ".md"
        out = root / "corpus" / name_md
        out.parent.mkdir(exist_ok=True)
        out.write_text(projected)
        docs[name_md] = sha(out.read_bytes())
        save(root / "provenance" / (name_md + ".grid.json"), g)
        w = load_workbook(file, read_only=True, data_only=True)
        ws = w.active
        native = {r[0].row: tuple(c.value for c in r) for r in ws.iter_rows() if r[0].value is not None}
        w.close()
        with cp.open(encoding="latin-1", newline="") as f:
            rows = list(csv.DictReader(f))
        xml = xml_sheet(file)
        assert xml[0] == g["worksheet"]
        data[yr] = (file.name, native, xml, rows, g, projected.splitlines())
    questions = []
    gold = []
    observations = []
    negatives = {}
    for ident, category, state, question, fields in CASES:
        questions.append({"id": ident, "question": question})
        claims = []
        for k, (year, field) in enumerate(fields, 1):
            name, native, xml, rows, g, lines = data[year]
            authorrow = next(r for r, v in native.items() if str(v[0]).lstrip(".") == state)
            xmlrow = next(
                int(addr[1:]) for addr, v in xml[1].items() if re.fullmatch(r"A\d+", addr) and v.lstrip(".") == state
            )
            assert authorrow == xmlrow and g["rowLabels"][str(xmlrow)].lstrip(".") == state
            title = g["titleRows"][0]
            claimid = f"{ident}C{k}"
            headers = {}
            csvv = None
            if field == "release":
                address = next(a for a, v in xml[1].items() if v.startswith("Release Date:"))
                row = int(address[1:])
                content = native[row][0].split(":", 1)[1].strip()
                assert content == xml[1][address].split(":", 1)[1].strip()
                evidence = [title, row]
            else:
                col = COLUMNS[field]
                address = f"{col}{authorrow}"
                val = native[authorrow][column_index_from_string(col) - 1]
                hdrs = header_chain(xml, col, *g["headerRows"])
                check_semantics(field, hdrs)
                headers = hdrs
                assert abs(float(xml[1][address]) - float(val)) < 1e-7
                csvv = csv_answer(rows, state, field)
                assert abs(csvv - float(val)) < 1e-6, (ident, field, csvv, val)
                content = f"{val:.1f}%" if field.endswith("Percent") and not field.startswith("rank") else f"{val:,}"
                evidence = sorted({title, authorrow, *(int(re.search(r"\d+", h)[0]) for h in hdrs)})
            label = LABELS.get(field, f"July 1, {field[-4:]} resident population")
            who = "" if field == "release" else f" for {state}"
            fact = f"Vintage 20{year}: {label}{who} is {content}."
            claims.append(
                {
                    "id": claimid,
                    "fact": fact,
                    "evidence": [{"file": name + ".md", "start": r, "end": r, "quote": lines[r - 1]} for r in evidence],
                }
            )
            observations.append(
                {
                    "id": claimid,
                    "source": name,
                    "sheet": xml[0],
                    "cell": address,
                    "raw": xml[1][address],
                    "edition": f"A{title}",
                    "rowHeader": f"A{authorrow}" if field != "release" else None,
                    "columnHeaders": headers,
                    "csvComputed": csvv,
                }
            )
        if not fields:
            if ident == "E11":
                fact = (
                    "The tables give April 1, 2020 and July 1 reference dates. They do not report New "
                    "Hampshire’s October 1, 2022 population."
                )
                assert all(
                    not re.search(r"oct(?:ober)?[. ]+1\b", " ".join(book[2][1].values()), re.I)
                    for book in data.values()
                )
            else:
                fact = (
                    "These workbooks report all-age resident population and contain no under-18 breakdown for Alaska."
                )
                assert all(
                    not re.search(r"\b(?:age|ages|aged|under 18|years old)\b", " ".join(book[2][1].values()), re.I)
                    for book in data.values()
                )
            claims = [{"id": ident + "C1", "fact": fact, "evidence": [], "abstention": True}]
            negatives[ident] = fact
        gold.append(
            {"id": ident, "question": question, "category": category, "unanswerable": not fields, "claims": claims}
        )
    qh = save(root / "evaluation/questions.json", questions)
    gh = save(root / "evaluation/gold.json", gold)
    audit = save(
        root / "provenance/independent-gold-check.json",
        {
            "nativeSHA256": originals,
            "ALLDATA": csvs,
            "observations": observations,
            "negatives": negatives,
            "method": (
                "Openpyxl authoring; independently decoded original OOXML values, merges, header paths, "
                "state rows, release labels, and separate Census ALLDATA counts, changes, percentages and "
                "state ranks."
            ),
        },
    )
    save(root / "provenance/sources.json", public_sources)
    return save(
        root / "evaluation/manifest.json",
        {
            "study": "Earlier Census vintages, original state population workbooks",
            "version": "1",
            "frozen": "2026-12-03",
            "documents": docs,
            "questionsSHA256": qh,
            "goldSHA256": gh,
            "nativeValidationSHA256": audit,
            "caseSpecSHA256": sha((specs / "cases.py").read_bytes()),
            "verifierSHA256": sha((specs / "seal.py").read_bytes()),
            "categoryCounts": dict(Counter(r["category"] for r in gold)),
            "requiredFacts": sum(len(r["claims"]) for r in gold),
            "method": (
                "Case definitions use original published tables only. No retrieval output or model response "
                "was used to select or validate them."
            ),
        },
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("library", type=Path)
    opts = a.parse_args()
    print(build(opts.library, Path(__file__).resolve().parent))
