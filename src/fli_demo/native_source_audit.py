"""Verify published lines against the original native cells/paragraphs, or resolve a citation."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook
from openpyxl.cell.read_only import EMPTY_CELL
from openpyxl.utils.cell import column_index_from_string, get_column_letter

from fli_demo.native_source import load_map, locate, sha


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def split_cells(line):
    """Read the single-line Markdown convention independently of the authoring functions."""
    if not (line.startswith("| ") and line.endswith(" |")):
        raise ValueError(f"Malformed Markdown row: {line[:80]}")
    content = line[2:-2]
    start = 0
    decoded, current = [], []
    while start < len(content):
        if content.startswith(" | ", start):
            decoded.append("".join(current))
            current = []
            start += 3
        elif content[start] == "\\":
            if start + 1 == len(content) or content[start + 1] not in "\\|rn":
                raise ValueError("Unexpected escape in Markdown table")
            current.append({"n": "\n", "r": "\r"}.get(content[start + 1], content[start + 1]))
            start += 2
        else:
            current.append(content[start])
            start += 1
    return [*decoded, "".join(current)]


def underlying(cell):
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v).upper()
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    if type(v) in {int, float} and re.fullmatch("0{2,}", cell.number_format or ""):
        return format(int(v), f"0{len(cell.number_format)}d")
    return str(v)


def audit_sheet(source, lines, mapping):
    book = load_workbook(source, read_only=True, data_only=False)
    try:
        sheet = book[mapping["sheet"]]
        sheet.reset_dimensions()
        mapped_rows, checked_lines = {}, set()
        for first, last, native, left, right, role, profile in mapping["ranges"]:
            for offset in range(last - first + 1):
                row, line = native + offset, first + offset
                verify(row not in mapped_rows and line not in checked_lines, "Duplicate line/row address")
                mapped_rows[row] = line, left, right, role, profile
                checked_lines.add(line)
        originals, outside = {}, {}
        header = next(item for item in mapping["ranges"] if item[5] == "header")
        count = checked = published = 0
        for number, row in enumerate(sheet.iter_rows(), 1):
            valued = [(j, c) for j, c in enumerate(row, 1) if c.value is not None and str(c.value).strip()]
            if number > mapping["headerRow"] and valued:
                count += 1
            if number in mapped_rows:
                _, left, right, _, _ = mapped_rows[number]
            elif number > mapping["headerRow"] and valued:
                left, right = header[3:5]
            else:
                left, right = 1, 0
            for j, c in enumerate(row, 1):
                if not left <= j <= right and c.value is not None:
                    verify(not str(c.value).strip(), f"Value outside native table on row {number}")
                    outside[get_column_letter(j) + str(number)] = c.value
            if number not in mapped_rows:
                if valued and (number <= mapping["headerRow"] or mapping["selection"] == "complete"):
                    raise ValueError(f"Missing original row {sheet.title}!{number}")
                continue
            line, left, right, role, profile = mapped_rows.pop(number)
            native = [row[j - 1] if j <= len(row) else EMPTY_CELL for j in range(left, right + 1)]
            verify(all(left <= j <= right for j, _ in valued), f"Outside column span at {sheet.title}!{number}")
            if role == "title":
                verify(lines[line - 1] == "# " + str(native[0].value) and len(native) == 1, "Title mismatch")
            else:
                values = split_cells(lines[line - 1])
                verify(values == [underlying(c) for c in native], f"Cell mismatch at {sheet.title} row {number}")
                verify((role == "header") == (number == mapping["headerRow"]), "Header source coordinate differs")
                if role == "data":
                    published += 1
            types = [list((c.data_type, type(c.value).__name__, c.number_format)) for c in native]
            recorded = [mapping["cellTypes"][i] for i in mapping["rowProfiles"][profile]]
            verify(types == recorded, f"Cell type/format mismatch at {sheet.title} row {number}")
            for offset, c in enumerate(native):
                key = get_column_letter(left + offset) + str(number)
                if key in mapping["numberNormalizations"]:
                    originals[key] = c.value.isoformat() if hasattr(c.value, "isoformat") else str(c.value)
            checked += len(native)
        verify(not mapped_rows and count == mapping["availableRows"], "Source coverage count differs")
        verify(published == mapping["selectedRows"], "Selected row count differs")
        verify(outside == dict(mapping["outsideTableWhitespace"]), "Out-of-table whitespace receipt differs")
        verify(originals == mapping["numberNormalizations"], "Typed normalization receipt differs")
        verify_generated(lines, checked_lines)
        return {"cells": checked, "availableDataRows": count, "publishedDataRows": published}
    finally:
        book.close()


def verify_generated(lines, checked_lines):
    for i, line in enumerate(lines, 1):
        if i not in checked_lines:
            verify(not line or re.fullmatch(r"\| (?:--- \| )*--- \|", line), f"Unmapped content on line {i}")


def audit_word(source, lines, mapping):
    doc = Document(source)
    physical = {p: n for n, p in enumerate(doc.element.body.iter(qn("w:p")), 1)}
    expected = set(physical.values())
    seen, checked_lines = set(), set()
    native_tables = [t for t in doc.element.body.iter(qn("w:tbl"))]
    paras = {n: Paragraph(p, doc).text for p, n in physical.items()}
    checked = 0
    for entry in mapping["lines"]:
        line = entry["line"]
        verify(line not in checked_lines, "Duplicate Word line")
        checked_lines.add(line)
        if entry["kind"] == "paragraph":
            p = entry["paragraph"]
            text = paras[p].split("\n")[entry["part"] - 1]
            if entry["outlineLevel"] and entry["part"] == 1:
                text = "#" * entry["outlineLevel"] + " " + text
            elif re.match(r"^\s*(?:#{1,6}(?:\s|$)|\|)", text):
                text = "\\" + text
            verify(lines[line - 1] == text, f"Word paragraph {p} differs")
            seen.add(p)
            continue
        row = Table(native_tables[entry["table"] - 1], doc).rows[entry["row"] - 1]
        values = split_cells(lines[line - 1])
        verify(values == [c.text for c in row.cells], f"Word table {entry['table']} row {entry['row']} differs")
        verify(len(entry["cells"]) == len(row.cells), "Mismatched Word cell count")
        for j, (c, origin) in enumerate(zip(row.cells, entry["cells"], strict=True), 1):
            verify(
                origin["column"] == j and origin["paragraphs"] == [physical[p._p] for p in c.paragraphs],
                "Word cell paragraph address differs",
            )
            verify(origin["lengths"] == [len(p.text) for p in c.paragraphs], "Word cell paragraph length differs")
            seen.update(origin["paragraphs"])
            checked += 1
    verify(seen == expected, "Omitted original Word paragraph or table cell")
    verify_generated(lines, checked_lines)
    return {"cells": checked, "paragraphs": len(expected), "tables": len(native_tables)}


def audit(originals, library):
    manifest = json.loads((library / "provenance/manifest.json").read_text())
    files = {p.name for p in originals.iterdir()}
    verify(files == set(manifest["originals"]), "Original directory membership differs")
    verify(set(manifest["snapshots"]) == {p.name for p in (library / "corpus").iterdir()}, "Snapshot inventory differs")
    for file, meta in manifest["originals"].items():
        verify(sha((originals / file).read_bytes()) == meta["sha256"], f"Original bytes changed: {file}")
    results = {}
    for name, summary in manifest["snapshots"].items():
        original = originals / summary["source"]
        path = library / "corpus" / name
        archive = library / "provenance" / (name + ".json.gz")
        verify(sha(archive.read_bytes()) == summary["mapSHA256"], f"Map bytes changed: {name}")
        mapping = load_map(library, name)
        verify(mapping["sourceSHA256"] == manifest["originals"][original.name]["sha256"], "Map has wrong original")
        verify(mapping["snapshot"] == name and mapping["file"] == original.name, "Map has wrong filename")
        verify(mapping["snapshotSHA256"] == summary["sha256"] == sha(path.read_bytes()), f"Snapshot changed: {name}")
        lines = path.read_text().splitlines()
        verify(len(lines) == mapping["lineCount"] == summary["lines"], "Line count differs")
        results[name] = (
            audit_sheet(original, lines, mapping)
            if original.suffix.lower() == ".xlsx"
            else audit_word(original, lines, mapping)
        )
    return {
        "verified": True,
        "manifestSHA256": sha((library / "provenance/manifest.json").read_bytes()),
        "snapshots": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("originals", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--locate", metavar="FILENAME")
    parser.add_argument("--lines", help="One-based snapshot line or first:last")
    parser.add_argument("--column", help="One-based native column or Excel letters")
    args = parser.parse_args()
    try:
        if args.locate:
            if not args.lines or not re.fullmatch(r"\d+(?::\d+)?", args.lines):
                raise ValueError("Provide --lines FIRST[:LAST] for a citation")
            a, *b = map(int, args.lines.split(":"))
            col = args.column
            if col:
                col = int(col) if col.isdigit() else column_index_from_string(col)
            manifest = json.loads((args.library / "provenance/manifest.json").read_text())
            summary = manifest["snapshots"][args.locate]
            mapping = load_map(args.library, args.locate)
            verify(sha((args.library / "corpus" / args.locate).read_bytes()) == summary["sha256"], "Snapshot changed")
            receipt = args.library / "provenance" / (args.locate + ".json.gz")
            verify(sha(receipt.read_bytes()) == summary["mapSHA256"], "Coordinate receipt changed")
            verify(sha((args.originals / mapping["file"]).read_bytes()) == mapping["sourceSHA256"], "Original changed")
            result = locate(mapping, a, b[0] if b else a, col)
        else:
            result = audit(args.originals, args.library)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
