"""Inspect original flat XLSX tables and open a physical data cell with its own header.

This optional reader records a worksheet as blank only after checking its original OOXML
part, relationships, and workbook scope. It never saves or converts the input workbook.
"""

from __future__ import annotations

import argparse
import io
import json
import re
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter

from .native_source import sha
from .native_source_excel import NS, sheet_features, typed_display, worksheet_snapshot

PART = re.compile(
    r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|xl/(?:workbook|styles|sharedStrings)\.xml|"
    r"xl/_rels/workbook\.xml\.rels|xl/theme/theme[0-9]+\.xml|xl/worksheets/(?:sheet[0-9]+\.xml|"
    r"_rels/sheet[0-9]+\.xml\.rels)|xl/(?:printerSettings/printerSettings[0-9]+\.bin|tables/table[0-9]+\.xml))"
)
# Only cell-free layout metadata used by Excel and openpyxl blank sheets. Unknown children,
# attributes, relationship IDs, cell records (even styled blanks), or text disqualify an omission.
BLANK = {
    "worksheet": (set(), {"dimension", "sheetViews", "sheetFormatPr", "sheetData", "pageMargins", "sheetPr"}),
    "sheetData": (set(), set()),
    "dimension": ({"ref"}, set()),
    "sheetViews": (set(), {"sheetView"}),
    "sheetView": ({"workbookViewId"}, {"selection"}),
    "selection": ({"activeCell", "sqref"}, set()),
    "sheetFormatPr": ({"defaultRowHeight", "baseColWidth"}, set()),
    "pageMargins": ({"left", "right", "top", "bottom", "header", "footer"}, set()),
    "sheetPr": (set(), {"outlinePr", "pageSetUpPr"}),
    "outlinePr": ({"summaryBelow", "summaryRight"}, set()),
    "pageSetUpPr": (set(), set()),
}
WORKBOOK_METADATA = {"fileVersion", "workbookPr", "bookViews", "sheets", "calcPr", "definedNames", "workbookProtection"}
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def xml_part(archive, path):
    data = archive.read(path)
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Unsupported XML document type declaration")
    return root


def check_package(archive):
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("Duplicate XLSX package part")
    for name in names:
        if not PART.fullmatch(name):
            raise ValueError(f"Unsupported workbook part: {name}")
        if name.endswith(".rels"):
            for rel in xml_part(archive, name):
                if rel.tag != REL + "Relationship" or rel.get("TargetMode", "Internal") != "Internal":
                    raise ValueError(f"Unsupported or external relationship in {name}")
    workbook = xml_part(archive, "xl/workbook.xml")
    if workbook.tag != NS + "workbook" or any(n.tag not in {NS + t for t in WORKBOOK_METADATA} for n in workbook):
        raise ValueError("Unsupported workbook-level structure")
    protection = workbook.find(NS + "workbookProtection")
    if protection is not None and (protection.attrib or len(protection)):
        raise ValueError("Workbook protection requires separate verification")
    if workbook.find(".//" + NS + "definedName") is not None:
        raise ValueError("Workbook-defined names or print ranges require separate verification")


def verified_blank(archive, sheet):
    path = PurePosixPath(sheet._worksheet_path)
    rels = str(path.parent / "_rels" / (path.name + ".rels"))
    if rels in archive.namelist():
        return False
    # Stream populated table parts; allocate a tree only for small blank-sheet candidates.
    if archive.getinfo(str(path)).file_size > 32768:
        return False
    root = xml_part(archive, str(path))
    if root.tag != NS + "worksheet" or len(root.findall(NS + "sheetData")) != 1:
        return False
    for node in root.iter():
        if not isinstance(node.tag, str) or not node.tag.startswith(NS):
            return False
        name = node.tag[len(NS) :]
        if name not in BLANK or (node.text or "").strip() or (node.tail or "").strip():
            return False
        attrs, children = BLANK[name]
        if set(node.attrib) - attrs or any(c.tag not in {NS + t for t in children} for c in node):
            return False
        if name == "dimension" and node.get("ref") not in {"A1", "A1:A1"}:
            return False
        if name == "selection" and any(v != "A1" for v in node.attrib.values()):
            return False
    return True


class TableIntake:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.suffix.lower() != ".xlsx":
            raise ValueError("Supply an original .xlsx workbook")
        raw = self.path.read_bytes()
        self.digest = sha(raw)
        self.tables = {}
        self.sheets = []
        self._opened_book = None
        self._scalars = {}
        with ZipFile(io.BytesIO(raw)) as archive:
            check_package(archive)
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
            try:
                if [s.title for s in book.worksheets] != book.sheetnames:
                    raise ValueError("Unsupported non-worksheet sheet")
                for sheet in book.worksheets:
                    part = sheet._worksheet_path
                    item = {"sheet": sheet.title, "state": sheet.sheet_state, "originalPart": part}
                    if verified_blank(archive, sheet):
                        item.update(role="verified_blank", worksheetSHA256=sha(archive.read(part)))
                    else:
                        _, profile = worksheet_snapshot(sheet, sheet_features(archive, sheet), None)
                        self.tables[sheet.title] = profile
                        header = next(r for r in profile["ranges"] if r[5] == "header")
                        item.update(
                            role="flat_table",
                            headerRow=profile["headerRow"],
                            dataRows=profile["availableRows"],
                            firstColumn=get_column_letter(header[3]),
                            lastColumn=get_column_letter(header[4]),
                        )
                    self.sheets.append(item)
            finally:
                book.close()
        if not self.tables:
            raise ValueError("No supported data tables in original workbook")

    def inventory(self):
        return {"file": self.path.name, "sha256": self.digest, "sheets": self.sheets}

    def open_cell(self, sheet, address, *, expected_sha256):
        raw = self.path.read_bytes()
        if expected_sha256 != self.digest or sha(raw) != self.digest:
            raise ValueError("Original workbook revision differs from the requested SHA-256")
        profile = self.tables.get(sheet)
        if profile is None:
            raise ValueError("Sheet has no verified data table")
        if not isinstance(address, str) or not (coord := re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", address)):
            raise ValueError("Supply one physical A1-style data address")
        col, row = column_index_from_string(coord[1]), int(coord[2])
        if not any(
            kind == "data" and left <= col <= right and native <= row <= native + end - start
            for start, end, native, left, right, kind, _ in profile["ranges"]
        ):
            raise ValueError("Address is outside this worksheet's verified physical data rows and columns")
        if self._opened_book is None:
            # Random-access cells are parsed only on the first pinned opening. Every later opening
            # still rehashes the file before using this immutable revision.
            self._opened_book = load_workbook(io.BytesIO(raw), data_only=False, keep_links=False)
        source = self._opened_book[sheet]
        if sheet not in self._scalars:
            part = next(item["originalPart"] for item in self.sheets if item["sheet"] == sheet)
            with ZipFile(io.BytesIO(raw)) as archive:
                root = xml_part(archive, part)
            self._scalars[sheet] = {
                cell.get("r"): (cell.get("t", "n"), cell.findtext(NS + "v")) for cell in root.iter(NS + "c")
            }

        def read(n):
            c = source.cell(n, col)
            raw_type, scalar = self._scalars[sheet].get(c.coordinate, (None, None))
            return {
                "ooxmlType": raw_type,
                "ooxmlScalar": scalar,
                "address": c.coordinate,
                "text": typed_display(c),
                "dataType": c.data_type,
                "numberFormat": c.number_format,
            }

        return {
            "file": self.path.name,
            "sha256": self.digest,
            "sheet": sheet,
            "header": read(profile["headerRow"]),
            "cell": read(row),
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workbook", type=Path)
    cli.add_argument("--sheet")
    cli.add_argument("--cell")
    cli.add_argument("--sha256")
    a = cli.parse_args()
    if any((a.sheet, a.cell, a.sha256)) and not all((a.sheet, a.cell, a.sha256)):
        cli.error("Opening a cell requires --sheet, --cell and --sha256 from the inventory")
    try:
        intake = TableIntake(a.workbook)
        result = intake.open_cell(a.sheet, a.cell, expected_sha256=a.sha256) if a.cell else intake.inventory()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        cli.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
