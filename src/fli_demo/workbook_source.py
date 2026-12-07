"""Snapshot a rectangular source table as citable lines with a reversible Excel row mapping."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter, range_boundaries


def display(cell):
    value = cell.value
    if cell.data_type in {"f", "e"}:
        raise ValueError(f"Expected source values, found formula or error at {cell.coordinate}")
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat()
    if isinstance(value, dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"Non-finite value at {cell.coordinate}")
    return str(value)


def table_line(cells):
    values = [display(c) for c in cells]
    if any("\n" in v or "\r" in v for v in values):
        raise ValueError("This one-line-per-row format requires single-line cells")
    return "| " + " | ".join(v.replace("\\", "\\\\").replace("|", "\\|") for v in values) + " |"


def snapshot(workbook: Path, sheet: str, title_cell: str, rectangle: str) -> tuple[str, dict]:
    """The first row of the rectangle supplies column names. Preserve source row order and blanks."""
    book = load_workbook(workbook, read_only=True, data_only=False)
    try:
        ws = book[sheet]
        title = display(ws[title_cell])
        if not title.strip() or "\n" in title or "\r" in title:
            raise ValueError("Expected a single-line source title")
        left, top, right, bottom = range_boundaries(rectangle)
        if not all((left, top, right, bottom)) or top >= bottom or right < left:
            raise ValueError("Expected a rectangular header and one or more data rows")
        if bottom > ws.max_row or right > ws.max_column:
            raise ValueError("Rectangle extends beyond the worksheet")
        rows = iter(ws.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right))
        header = next(rows)
        if not all(display(c).strip() for c in header):
            raise ValueError("Every column needs a printed label")
        lines = ["# " + title, "", table_line(header), "| " + " | ".join(["---"] * len(header)) + " |"]
        lines.extend(table_line(row) for row in rows)
        text = "\n".join(lines) + "\n"
        receipt = {
            "workbook": workbook.name,
            "workbookSHA256": hashlib.sha256(workbook.read_bytes()).hexdigest(),
            "worksheet": sheet,
            "snapshotSHA256": hashlib.sha256(text.encode()).hexdigest(),
            "title": {"line": 1, "cell": title_cell},
            "header": {
                "line": 3,
                "range": f"{get_column_letter(left)}{top}:{get_column_letter(right)}{top}",
            },
            "data": {
                "firstLine": 5,
                "lastLine": len(lines),
                "firstRow": top + 1,
                "lastRow": bottom,
                "firstColumn": get_column_letter(left),
                "lastColumn": get_column_letter(right),
            },
            "declaredRange": rectangle,
            "format": "Literal cell values in original order. Dates use ISO format. Markdown delimiters are escaped.",
        }
        return text, receipt
    finally:
        book.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--sheet", required=True)
    parser.add_argument("--title-cell", required=True)
    parser.add_argument("--range", dest="rectangle", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    text, receipt = snapshot(args.workbook, args.sheet, args.title_cell, args.rectangle)
    args.output.write_text(text, encoding="utf-8")
    args.receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
