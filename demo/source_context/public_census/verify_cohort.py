"""Rebuild the sealed Census questions from publisher cells and a separate flat data series."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
YEARS = (2024, 2025)
# Each reference identifies a vintage, workbook, state and metric independently of the retrieval representation.
# Ranks are recalculated from all 50 states and the District of Columbia in ALLDATA.
SPEC = json.loads(Path(__file__).with_name("case-spec.json").read_text())
CASES = SPEC["cases"]
ABSENCE = {int(k): v for k, v in SPEC["absent"].items()}


def sign(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def column(address):
    return re.match(r"[A-Z]+", address)[0]


def row(address):
    return int(re.search(r"\d+", address)[0])


class Native:
    def __init__(self, path):
        self.path = path
        with ZipFile(path) as z:
            sheets = ET.fromstring(z.read("xl/workbook.xml")).find(f"{NS}sheets")
            assert len(sheets) == 1
            self.sheet_name = sheets[0].attrib["name"]
            shared = ET.fromstring(z.read("xl/sharedStrings.xml"))
            strings = ["".join(x.itertext()) for x in shared]
            sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        self.cells = {}
        for c in sheet.findall(f".//{NS}sheetData/{NS}row/{NS}c"):
            value = c.findtext(f"{NS}v")
            if value is not None:
                self.cells[c.attrib["r"]] = strings[int(value)] if c.get("t") == "s" else value
        self.merged = [m.attrib["ref"] for m in sheet.findall(f".//{NS}mergeCell")]
        self.names = {v.lstrip("."): row(k) for k, v in self.cells.items() if column(k) == "A"}

    def labels(self, addr, last):
        char = column(addr)
        out = []
        for n in range(3, last + 1):
            address = f"{char}{n}"
            for merge in self.merged:
                a, b = merge.split(":")
                if column(a) <= char <= column(b) and row(a) <= n <= row(b):
                    address = a
                    break
            if address not in out:
                assert address in self.cells
                out.append(address)
        return out


def csv_measure(r, metric):
    if metric == "base":
        field = "ESTIMATESBASE2020"
        return Decimal(r[field]), {field: r[field]}
    if metric.startswith("jul"):
        field = f"POPESTIMATE{metric[3:]}"
        return Decimal(r[field]), {field: r[field]}
    end = max(int(k[-4:]) for k in r if k.startswith("POPESTIMATE"))
    last = f"POPESTIMATE{end}"
    first = f"POPESTIMATE{end - 1}" if "annual" in metric else "ESTIMATESBASE2020"
    change = Decimal(r[last]) - Decimal(r[first])
    inputs = {k: r[k] for k in (last, first)}
    if "annual" in metric:
        annual = f"NPOPCHG_{end}"
        assert change == Decimal(r[annual])
        inputs[annual] = r[annual]
    return (100 * change / Decimal(r[first]) if metric.endswith("pct") else change), inputs


def metric_spec(year, kind, metric):
    final = 5 if kind == "chg" else 4
    if metric in {"rank_na", "release"}:
        return final, ("T" if metric == "rank_na" else "A")
    col = {
        "base": "B",
        "annual_n": "N" if year == 2024 else "P",
        "annual_pct": "O" if year == 2024 else "Q",
        "cumulative_n": "P" if year == 2024 else "R",
        "cumulative_pct": "Q" if year == 2024 else "S",
        "rank_annual_n": "R" if year == 2024 else "T",
        "rank_annual_pct": "S" if year == 2024 else "U",
        "rank_cumulative_pct": "U" if year == 2024 else "W",
    }
    if metric.startswith("rank_jul"):
        return final, chr(ord("I" if year == 2024 else "J") + int(metric[-4:]) - 2020)
    if metric.startswith("jul"):
        return final, chr(ord("C") + int(metric[-4:]) - 2020)
    return final, col[metric]


def native_fact(ref, sheets, csvs):
    year, kind, state, metric = ref
    source = f"census{year % 100:02d}-{kind}.xlsx"
    book = sheets[source]
    last, col = metric_spec(year, kind, metric)
    assert book.sheet_name == f"NST-EST{year}-{kind.upper()}"
    title = re.sub(r"\s+", " ", book.cells["A2"])
    assert str(year) in title and ("Rankings" in title) == (kind == "chg")
    if metric == "release":
        address = "A68"
        val = book.cells[address].removeprefix("Release Date: ").strip()
        assert val == "January 2026"
        return (
            f"The Vintage {year} POP table was released in {val}.",
            [2, 68],
            {
                "source": source,
                "sheet": book.sheet_name,
                "cell": address,
                "raw": book.cells[address],
                "edition": "A2",
                "independentCheck": "Publisher release page identifies January 2026.",
            },
        )
    nums = csvs[year]
    own = next(r for r in nums if r["NAME"] == state)
    rank = metric.startswith("rank_")
    n = book.names[state]
    address = f"{col}{n}"
    labels = book.labels(address, last)
    rows = sorted({2, n, *(row(x) for x in labels)})
    label_text = {k: book.cells[k] for k in labels}
    path = " ".join(re.sub(r"\s+", " ", v) for v in label_text.values())
    assert ("Ranking" in path) == rank
    evidence = {
        "source": source,
        "sheet": book.sheet_name,
        "cell": address,
        "raw": book.cells[address],
        "edition": "A2",
        "rowHeader": f"A{n}",
        "columnHeaders": label_text,
    }
    if metric == "rank_na":
        assert state == "Puerto Rico" and book.cells[address] == "(X)" and "Not applicable" in book.cells["A65"]
        evidence["legend"] = "A65"
        return (
            "Puerto Rico has no reported national annual numeric-change rank. Its (X) marker means not applicable.",
            sorted(rows + [65]),
            evidence,
        )
    measure = metric.removeprefix("rank_")
    value, inputs = csv_measure(own, measure)
    if rank:
        cohort = [r for r in nums if int(r["SUMLEV"]) == 40 and r["NAME"] != "Puerto Rico"]
        assert len(cohort) == 51
        value = Decimal(1 + sum(csv_measure(r, measure)[0] > value for r in cohort))
        evidence["rankPopulation"] = "50 states and DC, descending, rank=1+count(greater)"
    if measure.startswith("jul"):
        assert measure[-4:] in path and "July 1" in path
        desc = f"July 1, {measure[-4:]} resident population"
    elif measure == "base":
        assert "April 1, 2020" in path and "Base" in path
        desc = "April 1, 2020 estimates base"
    else:
        norm = path.replace(" ", "")
        annual = measure.startswith("annual")
        assert ("July1," + str(year - 1) if annual else "April1,2020") in norm
        assert f"July1,{year}" in norm and ("Percent" if measure.endswith("pct") else "Number") in path
        start = f"July 1, {year - 1}" if annual else "April 1, 2020 base"
        unit = "percentage" if measure.endswith("pct") else "numeric"
        desc = f"{start} to July 1, {year} {unit} population change"
    native = Decimal(book.cells[address])
    if not rank and measure.endswith("pct"):
        assert abs(native - value) < Decimal("0.0000001")
        formatted = f"{value:+.1f}%"
    else:
        assert native == value
        formatted = f"{value:,.0f}"
    evidence["csvRecord"] = {"STATE": own["STATE"], "SUMLEV": own["SUMLEV"], "NAME": own["NAME"], **inputs}
    evidence["csvComputed"] = str(value)
    if rank:
        desc = f"national rank by {desc}"
    return f"Vintage {year} {kind.upper()} gives {state}'s {desc} as {formatted}.", rows, evidence


def build(args):
    originals, flat, study = args.originals, args.csv_dir, args.study
    books = {p.name: Native(p) for p in sorted(originals.glob("census*-*.xlsx"))}
    csvpaths = {year: flat / f"NST-EST{year}-ALLDATA.csv" for year in YEARS}
    datasets = {y: list(csv.DictReader(p.read_text(encoding="utf-8-sig").splitlines())) for y, p in csvpaths.items()}
    assert len(books) == 4 and all(len(v) == 66 for v in datasets.values())
    for book in books.values():
        assert "County" not in book.cells["A2"] and "Lancaster County" not in book.names
        assert "New Mexico" in book.names and "Rhode Island" in book.names
        header = " ".join(value for key, value in book.cells.items() if row(key) <= 5).lower()
        assert not any(term in header for term in ("age 65", "ages ", "age group", "2026"))
    questions, gold, observations = [], [], []
    for i, (category, question, refs) in enumerate(CASES, 1):
        qid = f"C{i:02}"
        claims = []
        for j, ref in enumerate(refs, 1):
            fact, rows, proof = native_fact(ref, books, datasets)
            name = proof["source"] + ".md"
            lines = (study / "corpus" / name).read_text().splitlines()
            sheet = books[proof["source"]]
            # Bind all native anchors to their original physical line and verify the raw native values.
            anchors = [proof["edition"], proof["cell"], *proof.get("columnHeaders", {})]
            anchors.extend(proof[k] for k in ("rowHeader", "legend") if k in proof)
            for address in anchors:
                line = lines[row(address) - 1]
                anchor = re.search(rf"(?:^| \| ){address}(?::[A-Z]+\d+)?=", line)
                assert anchor, address
                projected, _ = json.JSONDecoder().raw_decode(line[anchor.end() :])
                native = sheet.cells[address]
                if projected != native:
                    assert re.fullmatch(r"-?\d+\.\d+(?:[Ee][+-]?\d+)?", native), (address, native)
                    assert float(projected) == float(native), (address, projected, native)
                    proof.setdefault("equivalentDecimalRendering", {})[address] = projected
            claim_id = f"{qid}C{j}"
            observations.append({"id": claim_id, **proof})
            evidence = [{"file": name, "start": r, "end": r, "quote": lines[r - 1]} for r in rows]
            claims.append({"id": claim_id, "fact": fact, "evidence": evidence})
        if not refs:
            claims = [{"id": f"{qid}C1", "fact": ABSENCE[i], "evidence": [], "abstention": True}]
        questions.append({"id": qid, "question": question})
        gold.append({**questions[-1], "category": category, "unanswerable": not bool(refs), "claims": claims})
    ev = study / "evaluation"
    save(ev / "questions.json", questions)
    save(ev / "gold.json", gold)
    native_receipt = study / "provenance" / "independent-gold-check.json"
    save(
        native_receipt,
        {
            "nativeSHA256": {n: sign(b.path) for n, b in books.items()},
            "ALLDATA": {
                str(y): {
                    "url": f"https://www2.census.gov/programs-surveys/popest/datasets/2020-{y}/state/totals/{p.name}",
                    "sha256": sign(p),
                }
                for y, p in csvpaths.items()
            },
            "observations": observations,
            "negatives": {
                "C13": (
                    "All four native title/header rows describe whole resident populations, with no age "
                    "group dimension."
                ),
                "C14": "County is absent from all native geographic scopes and there is no corresponding county row.",
                "C15": "Both native POP and CHG tables end on July 1 of their vintage.",
            },
            "method": (
                "Values and coordinates from independently parsed original OOXML and native merges. "
                "ALLDATA series verify every numeric fact, including percentages and 51-geography "
                "ranks. Official release page or original worksheet legend verifies the two "
                "nonnumeric facts."
            ),
        },
    )
    manifest = {
        "study": "US Census annual state population workbook transfer",
        "version": "1",
        "frozen": "2026-12-03",
        "documents": {p.name: sign(p) for p in sorted((study / "corpus").glob("*.md"))},
        "questionsSHA256": sign(ev / "questions.json"),
        "goldSHA256": sign(ev / "gold.json"),
        "nativeValidationSHA256": sign(native_receipt),
        "verifierSHA256": sign(Path(__file__)),
        "caseSpecSHA256": sign(Path(__file__).with_name("case-spec.json")),
        "categoryCounts": dict(Counter(c[0] for c in CASES)),
        "requiredFacts": sum(len(g["claims"]) for g in gold),
        "method": (
            "Independent source-only authoring. Question selection and verification precede any "
            "retrieval or reader run. Each positive fact names its workbook, native title, "
            "value row and all distinct governing header rows. No search outputs, model "
            "completions or performance metrics informed authoring."
        ),
    }
    save(ev / "manifest.json", manifest)
    print(
        f"{len(gold)} questions, {len(observations)} positive claims, "
        f"{sum(g['unanswerable'] for g in gold)} abstentions; seal {sign(ev / 'manifest.json')}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ["--originals", "--csv-dir", "--study"]:
        parser.add_argument(flag, type=Path, required=True)
    build(parser.parse_args())
