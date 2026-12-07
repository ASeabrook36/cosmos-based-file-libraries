"""Audit each projected cell, merged span, row key and column path of the four complete source worksheets."""

import argparse
import json
import re
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from verify_cohort import NS, Native, row, sign


def entries(line):
    items = {}
    decoder = json.JSONDecoder()
    while line:
        address, rest = line.split("=", 1)
        value, end = decoder.raw_decode(rest)
        assert isinstance(value, str) and address not in items
        items[address] = value
        rest = rest[end:]
        assert not rest or rest.startswith(" | ")
        line = rest[3:]
    return items


def audit(base):
    sheets = {}
    for workbook in sorted((base / "originals").glob("*.xlsx")):
        doc = workbook.name + ".md"
        path = base / "corpus" / doc
        source = path.read_text().splitlines()
        native = Native(workbook)
        with ZipFile(workbook) as book:
            sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
        numerics = {c.get("r") for c in sheet.findall(f".//{NS}sheetData/{NS}row/{NS}c") if c.get("t", "n") == "n"}
        meta_file = base / "provenance" / (doc + ".grid.json")
        meta = json.loads(meta_file.read_bytes())
        assert meta["sourceSHA256"] == sign(path) and meta["workbookSHA256"] == sign(workbook)
        assert meta["worksheet"] == native.sheet_name
        first, last = meta["headerRows"]
        assert first == 3 and last == (5 if "-chg" in doc else 4)  # publisher's independent native description in A1
        native_groups = {v.split(":")[0]: v for v in native.merged}
        seen = set()
        decimals = 0
        for n, line in enumerate(source, 1):
            cell = entries(line)
            assert list(cell) == meta["cellRanges"][n - 1]
            for span, value in cell.items():
                key = span.split(":")[0]
                assert row(key) == n and key in native.cells and key not in seen
                assert native_groups.get(key, key) == span
                if key not in numerics:
                    assert value == native.cells[key]
                else:
                    raw = native.cells[key]
                    if re.fullmatch(r"-?\d+", raw):
                        assert value == raw
                    else:
                        assert Decimal(raw) == Decimal(value) or float(raw) == float(value)
                        decimals += Decimal(raw) != Decimal(value)
                seen.add(key)
        assert seen == set(native.cells)
        for col, path_cells in meta["columnPaths"].items():
            assert [span.split(":")[0] for span in path_cells] == native.labels(col + str(last + 1), last)
        assert all(native.cells[meta["keyColumn"] + n] == label for n, label in meta["rowLabels"].items())
        sheets[doc] = {
            "sourceSHA256": sign(workbook),
            "snapshotSHA256": sign(path),
            "mapSHA256": sign(meta_file),
            "nativeNonemptyCells": len(seen),
            "physicalRows": len(source),
            "rowKeys": len(meta["rowLabels"]),
            "columnPaths": len(meta["columnPaths"]),
            "nativeMergedRanges": len(native.merged),
            "equivalentFloatSpellings": decimals,
        }
    assert len(sheets) == 4
    return {"sheets": sheets, "azureSpendUSD": 0, "modelCalls": 0}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("library", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    out = json.dumps(audit(a.library), indent=2) + "\n"
    if a.output:
        a.output.write_text(out)
    print(out)
