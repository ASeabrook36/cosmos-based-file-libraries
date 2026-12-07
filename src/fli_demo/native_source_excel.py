"""Discover one authored flat table per worksheet, retaining native row, column, type and display-format mappings."""

from __future__ import annotations

import datetime as dt
import io
import math
import posixpath
import re
from functools import lru_cache
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.cell.read_only import EMPTY_CELL
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries

from fli_demo.workbook_source import display

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXTRA_LINE_BREAK = re.compile(r"[\v\f\x1c-\x1e\x85\u2028\u2029]")


def encoded(value):
    """A reversible one-line projection of a cell, including embedded Word paragraph breaks."""
    if EXTRA_LINE_BREAK.search(value):
        raise ValueError("Unsupported Unicode line separator in a table cell")
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\r", "\\r").replace("\n", "\\n")


def table(values):
    return "| " + " | ".join(encoded(v) for v in values) + " |"


def divider(width):
    return "| " + " | ".join(["---"] * width) + " |"


@lru_cache(maxsize=256)
def padding_width(number_format):
    return len(number_format) if number_format and re.fullmatch(r"0{2,}", number_format) else 0


def typed_display(cell):
    value = display(cell)
    # Printed fixed-width numeric identifiers, e.g. numeric 501 with Excel format 00000.
    if type(cell.value) in (int, float) and (width := padding_width(cell.number_format)):
        if cell.value < 0 or not math.isfinite(cell.value) or int(cell.value) != cell.value:
            raise ValueError(f"Non-integer identifier with zero-padding at {cell.coordinate}")
        return str(int(cell.value)).zfill(width)
    return value


def table_definition(archive, sheet_path, ident):
    """Read a native Excel Table declaration to disambiguate a worksheet of entirely textual data."""
    directory, filename = posixpath.split(sheet_path)
    relationships = etree.fromstring(archive.read(posixpath.join(directory, "_rels", filename + ".rels")))
    targets = [
        r.get("Target")
        for r in relationships
        if r.get("Id") == ident
        and r.get("Type", "").endswith("/table")
        and r.get("TargetMode", "Internal") == "Internal"
    ]
    if len(targets) != 1:
        raise ValueError("No unique internal Excel Table definition")
    target = targets[0]
    path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(directory, target))
    info = etree.fromstring(archive.read(path))
    if info.tag != NS + "table" or info.get("headerRowCount", "1") != "1" or info.get("totalsRowCount", "0") != "0":
        raise ValueError("Expected one header and no totals row in Excel Table")
    if info.find(".//" + NS + "calculatedColumnFormula") is not None:
        raise ValueError("Calculated Excel Table columns are unsupported")
    return {
        "name": info.get("displayName"),
        "range": info.get("ref"),
        "columns": [c.get("name") for c in info.findall("./" + NS + "tableColumns/" + NS + "tableColumn")],
    }


def sheet_features(archive, worksheet):
    """Read geometry and hidden ranges that openpyxl's read-only sheet iterator omits."""
    features = {"merges": [], "hiddenRows": [], "hiddenColumns": [], "filters": []}
    reject = {
        "drawing",
        "legacyDrawing",
        "picture",
        "hyperlink",
        "oleObjects",
        "extLst",
        "dataValidations",
        "scenarios",
        "dataConsolidate",
    }
    archive_path = worksheet._worksheet_path
    # Clearing each complete row keeps memory bounded. Restricting Python events to
    # the structural tags avoids callbacks for every scalar in large worksheets.
    special = {
        "tablePart",
        "mergeCell",
        "row",
        "col",
        "autoFilter",
        "oddHeader",
        "evenHeader",
        "firstHeader",
        "oddFooter",
        "evenFooter",
        "firstFooter",
    }
    tags = tuple(NS + name for name in special | reject)
    with archive.open(archive_path) as xml:
        for _, node in etree.iterparse(xml, events=("end",), tag=tags, resolve_entities=False, no_network=True):
            tag = etree.QName(node).localname
            if tag in reject:
                raise ValueError(f"Unsupported worksheet element {tag} on {worksheet.title}")
            if (
                tag in {"oddHeader", "evenHeader", "firstHeader", "oddFooter", "evenFooter", "firstFooter"}
                and node.text
            ):
                raise ValueError(f"Printed page {tag} contains text on {worksheet.title}")
            if tag == "tablePart":
                if "tableDefinition" in features:
                    raise ValueError(f"Multiple Excel Tables on {worksheet.title}")
                rel = node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                features["tableDefinition"] = table_definition(archive, archive_path, rel)
            if tag == "mergeCell":
                features["merges"].append(node.get("ref"))
            if tag == "row" and node.get("hidden") in {"1", "true"}:
                features["hiddenRows"].append(int(node.get("r")))
            if tag == "col" and node.get("hidden") in {"1", "true"}:
                features["hiddenColumns"].append([int(node.get("min")), int(node.get("max"))])
            if tag == "autoFilter":
                features["filters"].append(node.get("ref"))
            node.clear()
            while node.getprevious() is not None:
                del node.getparent()[0]
    return features


def nonempty(row):
    return [
        i for i, c in enumerate(row, 1) if c.value is not None and (not isinstance(c.value, str) or c.value.strip())
    ]


DATE_LABEL = re.compile(
    r"(?:effective(?:\s+(?:date|from|through))?|published(?:\s+on)?|"
    r"issued(?:\s+on)?|as[ -]of|revised(?:\s+on)?|valid\s+(?:from|through|until))",
    re.I,
)
DATE_TEXT = re.compile(
    r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|"
    r"(?:Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)"
    r"\s+\d{1,2},?\s+\d{4})\b",
    re.I,
)


def date_preamble(row, indices):
    if len(indices) not in {1, 2}:
        return False
    values = [row[i - 1].value for i in indices]
    if len(values) == 1:
        if not isinstance(values[0], str):
            return False
        text = values[0].strip()
        match = DATE_LABEL.match(text)
        return bool(
            match
            and re.fullmatch(r"[\s,:–—-]+", text[match.end() :][:1])
            and DATE_TEXT.fullmatch(text[match.end() :].lstrip(" \t,:–—-"))
        )
    label, value = values
    return (
        isinstance(label, str)
        and DATE_LABEL.fullmatch(label.strip().rstrip(":"))
        and (isinstance(value, dt.date) or (isinstance(value, str) and DATE_TEXT.fullmatch(value.strip())))
    )


def valid_headers(labels):
    texts = [str(label).strip().casefold() for label in labels]
    return len(labels) >= 2 and all(isinstance(v, str) and v.strip() for v in labels) and len(set(texts)) == len(labels)


def worksheet_snapshot(worksheet, features, selected):
    if selected is not None:
        if not isinstance(selected, list) or any(type(i) is not int or i < 1 for i in selected):
            raise ValueError("A worksheet selection must list positive native row numbers")
        if not selected or len(selected) != len(set(selected)):
            raise ValueError("A worksheet selection must contain unique data rows")
        selected = set(selected)
    worksheet.reset_dimensions()  # Do not truncate facts to a stale XML dimension hint.
    rows = iter(enumerate(worksheet.iter_rows(), 1))
    receipt = {
        "kind": "worksheet",
        "sheet": worksheet.title,
        "sheetState": worksheet.sheet_state,
        "ranges": [],
        "rowProfiles": [],
        "cellTypes": [],
        "outsideTableWhitespace": [],
        "numberNormalizations": {},
        **features,
    }
    lines, profile_ids, type_ids = [], {}, {}

    def add(number, left, cells, role, values):
        lines.append("# " + values[0] if role == "title" else table(values))
        profile = []
        for offset, cell in enumerate(cells):
            key = (cell.data_type, type(cell.value).__name__, cell.number_format)
            if key not in type_ids:
                type_ids[key] = len(type_ids)
                receipt["cellTypes"].append(list(key))
            profile.append(type_ids[key])
            if isinstance(cell.value, (dt.date, dt.time, dt.timedelta)) or (
                type(cell.value) in (int, float) and values[offset] != str(cell.value)
            ):
                address = get_column_letter(left + offset) + str(number)
                receipt["numberNormalizations"][address] = (
                    cell.value.isoformat() if hasattr(cell.value, "isoformat") else str(cell.value)
                )
        profile = tuple(profile)
        if profile not in profile_ids:
            profile_ids[profile] = len(profile_ids)
            receipt["rowProfiles"].append(list(profile))
        line = len(lines)
        right, pid = left + len(cells) - 1, profile_ids[profile]
        ranges = receipt["ranges"]
        if ranges and ranges[-1][1] + 1 == line and ranges[-1][3:] == [left, right, role, pid]:
            prior = ranges[-1]
            if prior[2] + line - prior[0] == number:
                prior[1] = line
                return
        ranges.append([line, line, number, left, right, role, pid])

    def outside(number, row, left, right):
        if left == 1 and len(row) <= right:
            return
        for i, cell in enumerate(row, 1):
            if left <= i <= right or cell.value is None:
                continue
            if display(cell).strip():
                raise ValueError(f"Value outside header span at {get_column_letter(i)}{number}")
            receipt["outsideTableWhitespace"].append([get_column_letter(i) + str(number), cell.value])

    def next_content():
        for n, r in rows:
            if nonempty(r):
                return n, r
            outside(n, r, 1, 0)
        return 0, ()

    number, row = next_content()
    indices = nonempty(row)
    title_row = None
    if len(indices) == 1 and not date_preamble(row, indices):
        title_row = number
        i = indices[0]
        cell = row[i - 1]
        if not isinstance(cell.value, str) or "\n" in cell.value or "\r" in cell.value:
            raise ValueError("Expected a single textual title before the table")
        encoded(cell.value)  # Reject line separators that would change citation boundaries.
        outside(number, row, i, i)
        add(number, i, [cell], "title", [typed_display(cell)])
        lines.append("")
        number, row = next_content()
        indices = nonempty(row)
    while date_preamble(row, indices):
        left, right = indices[0], indices[-1]
        outside(number, row, left, right)
        cells = row[left - 1 : right]
        add(number, left, cells, "context", [typed_display(c) for c in cells])
        lines.append("")
        number, row = next_content()
        indices = nonempty(row)
    if len(indices) < 2:
        raise ValueError(f"Could not find a contiguous table header on {worksheet.title}")
    left, right = indices[0], indices[-1]
    headers = row[left - 1 : right]
    labels = [c.value for c in headers]
    if not valid_headers(labels):
        raise ValueError(f"Ambiguous, sparse or duplicate table header at {worksheet.title} row {number}")
    for region in features["merges"]:
        _, top, _, bottom = range_boundaries(region)
        if top != title_row or bottom != title_row:
            raise ValueError(f"Merged cells in flat table at {worksheet.title}!{region}")
    outside(number, row, left, right)
    add(number, left, headers, "header", [typed_display(c) for c in headers])
    lines.append(divider(len(headers)))
    header_row = number
    count = published = 0
    gap = None
    typed_record = False
    seen = set()
    for n, r in rows:
        indices = nonempty(r)
        if not indices:
            if gap is None:
                gap = n
            # Style-only and trailing blank rows do not supply facts. Retain literal whitespace cells.
            outside(n, r, 1, 0)
            continue
        if gap is not None:
            raise ValueError(f"Separated data after blank row {gap} on {worksheet.title}; multiple tables unsupported")
        outside(n, r, left, right)
        cells = tuple(r[left - 1 : right]) + (EMPTY_CELL,) * max(0, right - max(len(r), left - 1))
        if len(indices) == 1 and isinstance(r[indices[0] - 1].value, str):
            raise ValueError(f"Ambiguous text-only separator or footer on {worksheet.title} row {n}")
        if cells[0].value == labels[0] and [c.value for c in cells] == labels:
            raise ValueError(f"Repeated table header at {worksheet.title} row {n}")
        values = [typed_display(c) for c in cells]  # Validate even data deliberately excluded by selection.
        if not typed_record:
            typed_record = any(c.value is not None and not isinstance(c.value, str) for c in cells)
        count += 1
        if selected is not None and n not in selected:
            if any(EXTRA_LINE_BREAK.search(v) for v in values):
                raise ValueError(f"Unsupported Unicode line separator on {worksheet.title} row {n}")
            continue
        if selected is not None:
            seen.add(n)
        published += 1
        add(n, left, cells, "data", values)
    if not count:
        raise ValueError(f"No data below header on {worksheet.title}")
    declared_header = any(range_boundaries(ref)[:3] == (left, header_row, right) for ref in features["filters"])
    definition = features.get("tableDefinition")
    if definition is not None:
        if definition["columns"] != labels or range_boundaries(definition["range"]) != (
            left,
            header_row,
            right,
            header_row + count,
        ):
            raise ValueError(f"Excel Table declaration differs from the physical table on {worksheet.title}")
        declared_header = True
    if not typed_record and not declared_header:
        raise ValueError(f"All-text table has no declared header on {worksheet.title}; source layout is ambiguous")
    if selected is not None and seen != selected:
        raise ValueError(f"Selection includes non-data rows on {worksheet.title}: {sorted(selected - seen)}")
    receipt.update(
        availableRows=count,
        selectedRows=published,
        selection="complete" if selected is None else "explicit",
        headerRow=header_row,
    )
    return lines, receipt


def worksheet_snapshots(source, selections):
    if not isinstance(selections, dict):
        raise ValueError("Workbook selection must map sheet names to native row lists")
    with ZipFile(io.BytesIO(source)) as archive:
        for name in archive.namelist():
            if name.startswith(
                (
                    "xl/charts/",
                    "xl/chartsheets/",
                    "xl/drawings/",
                    "xl/media/",
                    "xl/comments",
                    "xl/externalLinks/",
                    "xl/pivotTables/",
                    "xl/embeddings/",
                )
            ):
                raise ValueError(f"Unsupported worksheet content: {name}")
        book = load_workbook(io.BytesIO(source), read_only=True, data_only=False)
        try:
            if set(selections) - set(book.sheetnames):
                raise ValueError("Selection references unknown worksheet")
            for index, worksheet in enumerate(book.worksheets, 1):
                part = "" if len(book.worksheets) == 1 else f".sheet-{index}"
                yield (
                    part,
                    *worksheet_snapshot(worksheet, sheet_features(archive, worksheet), selections.get(worksheet.title)),
                )
        finally:
            book.close()
