"""Reopen every accepted UCI table cell and compare coordinates, values and formats to independent OOXML reads."""

from __future__ import annotations

import argparse
import io
import json
import posixpath
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fli_demo.file_library_import import build
from fli_demo.native_source import sha
from fli_demo.table_intake import TableIntake

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ORIGINALS = HERE / "originals"
OUT = ROOT / "records/table-citation-lab-20261206/intake/audit.json"
EXPECTED = {
    "ENB2012_data.xlsx": "0089fcffc1415e41e2ff63730cca5280efe54fc43d722dfde1b0aaa808e35dc4",
    "Immunotherapy.xlsx": "ae49e95a0ce4c32bac7622df8ba8ad0d01726ed00bb9da3fdee6a9e1b3c076d3",
}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def check_all(intake, raw):
    with ZipFile(io.BytesIO(raw)) as z:
        book = ET.fromstring(z.read("xl/workbook.xml"))
        relationships = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        physical = {
            s.get("name"): posixpath.normpath(posixpath.join("xl", relationships[s.get(R + "id")]))
            for s in book.find(NS + "sheets")
        }
        labels = ["".join(item.itertext()) for item in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        styles = [v.get("numFmtId") for v in ET.fromstring(z.read("xl/styles.xml")).find(NS + "cellXfs")]
        formats = {"0": "General", "1": "0", "2": "0.00"}
        assert list(physical) == [s["sheet"] for s in intake.inventory()["sheets"]]
        checked = Counter()
        for s in intake.sheets:
            assert physical[s["sheet"]] == s["originalPart"]
            original = ET.fromstring(z.read(s["originalPart"]))
            cells = list(original.iter(NS + "c"))
            if s["role"] == "verified_blank":
                assert not cells and not list(original.find(NS + "sheetData"))
                continue
            assert s["headerRow"] == 1 and s["firstColumn"] == "A" and s["lastColumn"] == "J" and s["dataRows"] == 768
            header = {}
            for c in cells:
                ref = c.attrib["r"]
                col, n = re.fullmatch(r"([A-Z]+)([0-9]+)", ref).groups()
                value = c.findtext(NS + "v")
                if value is None:
                    checked["valueFreeCellRecords"] += 1
                    continue
                if n == "1":
                    assert c.attrib["t"] == "s" and col not in header
                    header[col] = (ref, labels[int(value)])
                    checked["headers"] += 1
                    continue
                assert c.get("t", "n") == "n" and col in header and 2 <= int(n) <= 769
                stored = intake.open_cell(s["sheet"], ref, expected_sha256=intake.digest)
                assert (stored["header"]["address"], stored["header"]["text"]) == header[col]
                assert stored["cell"]["address"] == ref and stored["cell"]["dataType"] == "n"
                assert stored["cell"]["ooxmlScalar"] == value and stored["cell"]["ooxmlType"] == "n"
                assert float(stored["cell"]["text"]) == float(value)
                checked["normalizedSpellings"] += stored["cell"]["text"] != value
                assert stored["cell"]["numberFormat"] == formats[styles[int(c.attrib.get("s", 0))]]
                checked["dataCellsReopened"] += 1
        assert checked["headers"] == 10 and checked["dataCellsReopened"] == 7680
        return dict(checked)


def collect():
    records = {}
    for name, expected in EXPECTED.items():
        p = ORIGINALS / name
        raw = p.read_bytes()
        assert sha(raw) == expected
        with TemporaryDirectory() as temp:
            originals = Path(temp) / "originals"
            originals.mkdir()
            (originals / name).write_bytes(raw)
            try:
                build(originals, Path(temp) / "index")
            except ValueError as exc:
                reason = str(exc)
            else:
                raise AssertionError("Frozen importer unexpectedly accepted a withheld original")
        r = {"bytes": len(raw), "sha256": expected, "frozenImporterRejection": reason}
        try:
            intake = TableIntake(p)
        except ValueError as exc:
            assert name == "Immunotherapy.xlsx" and "drawing" in str(exc).lower()
            r["status"] = "unsupported"
            r["reason"] = str(exc)
        else:
            assert name == "ENB2012_data.xlsx"
            r.update(
                status="qualified",
                inventory=intake.inventory(),
                independentChecks=check_all(intake, raw),
                example=intake.open_cell("Φύλλο1", "I2", expected_sha256=expected),
            )
        assert p.read_bytes() == raw
        records[name] = r
    return records


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    output = collect()
    if args.verify or OUT.is_file():
        assert output == json.loads(OUT.read_bytes())
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: {"status": v["status"], **v.get("independentChecks", {})} for k, v in output.items()}))
