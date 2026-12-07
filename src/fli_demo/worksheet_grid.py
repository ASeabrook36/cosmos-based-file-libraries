"""Preserve authored multilevel column headers and physical worksheet coordinates for retrieval."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter, range_boundaries

from .native_source_excel import typed_display

DECLARED = re.compile(r"row headers? in column ([a-z]+) and column headers? in rows? (\d+) (?:through|to) (\d+)", re.I)
EDITION = re.compile(r"^(release date|publication date|published|effective date|valid from|valid through)\s*:", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def project(workbook, *, header_rows=None, key_column=None):
    """Project literal cell content; decoration-only cells do not extend a table's width."""
    book = load_workbook(workbook, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1:
            raise ValueError("This adapter requires one explicitly scoped worksheet per input file")
        sheet = book.active
        anchors = {}
        cells = {}
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                if cell.comment or cell.hyperlink:
                    raise ValueError(f"Additional source content at {sheet.title}!{cell.coordinate}")
                text = typed_display(cell)
                if any(c in text for c in "\v\f\x1c\x1d\x1e\x85\u2028\u2029"):
                    raise ValueError(f"Unsupported line break at {cell.coordinate}")
                cells[cell.row, cell.column] = text
                anchors[cell.row, cell.column] = cell.coordinate
        if not cells:
            raise ValueError("Empty worksheet")
        declarations = [m.groups() for v in cells.values() for m in [DECLARED.search(v)] if m]
        if header_rows is None and key_column is None:
            if len(set(declarations)) != 1:
                raise ValueError("Supply the native header rows and row-key column for this worksheet")
            label, top, bottom = declarations[0]
            first, last, key = int(top), int(bottom), column_index_from_string(label.upper())
        elif header_rows and key_column:
            first, last = header_rows
            key = column_index_from_string(key_column.upper())
        else:
            raise ValueError("Header rows and row-key column must be supplied together")
        last_row = max(r for r, _ in cells)
        if not 1 <= first <= last < last_row:
            raise ValueError("Native header rows outside supported worksheet bounds")
        merges = {}
        for span in sheet.merged_cells.ranges:
            left, top, right, bottom = span.bounds
            if (top, left) not in anchors:
                continue
            anchors[top, left] = str(span)
            if bottom < first or top > last:
                continue
            if top < first or bottom > last:
                raise ValueError("Merged header crosses the declared table header")
            for r in range(top, bottom + 1):
                for c in range(left, right + 1):
                    if (r, c) in merges:
                        raise ValueError("Overlapping merged headers")
                    merges[r, c] = top, left
        width = max(c for r, c in cells.keys() | merges.keys() if first <= r <= last)
        if not 1 <= key <= width:
            raise ValueError("Row key is outside the detected columns")
        paths = {}
        for c in range(1, width + 1):
            path = []
            for r in range(first, last + 1):
                location = merges.get((r, c), (r, c))
                if location in cells and (not path or path[-1] != anchors[location]):
                    path.append(anchors[location])
            if not path:
                raise ValueError(f"No printed header for column {get_column_letter(c)}")
            paths[get_column_letter(c)] = path
        rows = {}
        for (r, c), value in sorted(cells.items()):
            rows.setdefault(r, []).append((c, value, anchors[r, c]))
        lines = []
        keys, date_lines, titles, locations = {}, [], [], []
        for r in range(1, last_row + 1):
            row = rows.get(r, [])
            lines.append(
                " | ".join(f"{coordinate}={json.dumps(value, ensure_ascii=False)}" for _, value, coordinate in row)
            )
            locations.append([item[2] for item in row])
            if first > r and len(row) == 1 and not DECLARED.search(row[0][1]):
                # Full-width native title, independently distinguishable from a mere date or note.
                span = range_boundaries(row[0][2])
                if span[0] == 1 and span[2] >= width and not EDITION.match(row[0][1]):
                    titles.append(r)
            if len(row) == 1 and EDITION.match(row[0][1]):
                date_lines.append(r)
            if r > last and len(row) > 1 and (r, key) in cells:
                if any(c > width or ":" in ref for c, _, ref in row):
                    raise ValueError(f"Unexpected merged body or second table in row {r}")
                keys[str(r)] = cells[r, key]
        if not keys:
            raise ValueError("No data rows with an original row label")
        source = "\n".join(lines) + "\n"
        metadata = {
            "workbook": workbook.name,
            "worksheet": sheet.title,
            "workbookSHA256": digest(workbook.read_bytes()),
            "sourceSHA256": digest(source.encode()),
            "headerRows": [first, last],
            "keyColumn": get_column_letter(key),
            "titleRows": titles,
            "dateRows": date_lines,
            "rowLabels": keys,
            "columnPaths": paths,
            "cellRanges": locations,
        }
        return source, metadata
    finally:
        book.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("target", type=Path, help="Root with corpus/ and provenance/ subdirectories")
    parser.add_argument("--header-rows", nargs=2, type=int)
    parser.add_argument("--key-column")
    args = parser.parse_args()
    text, profile = project(args.workbook, header_rows=args.header_rows, key_column=args.key_column)
    name = args.workbook.name + ".md"
    for path, value in [
        (args.target / "corpus" / name, text),
        (args.target / "provenance" / (name + ".grid.json"), json.dumps(profile, ensure_ascii=False, indent=2) + "\n"),
    ]:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_text() != value:
            raise FileExistsError(f"Refusing to replace a different projection at {path}")
    (args.target / "corpus" / name).write_text(text)
    (args.target / "provenance" / (name + ".grid.json")).write_text(
        json.dumps(profile, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
