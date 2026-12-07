"""Recognize complete finite tables and bind every operand to a native source coordinate."""

import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256

from docx import Document
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from demo.library_transfer.capabilities.manifest import structure_lines
from demo.library_transfer.verified_table_ops import operation
from fli_demo.native_source_excel import table as native_line
from fli_demo.native_source_excel import typed_display

DIVIDER = re.compile(r":?-{3,}:?")
SIMPLE_FORMAT = re.compile(r"(?:General|0(?:\.0+)?|#,##0(?:\.0+)?|@)", re.I)
MAX_ROWS = 10000
MAX_COLS = 32
MAX_CELL_BYTES = 640


@dataclass
class SourceTable:
    doc: str
    file: str
    revision: str
    place: str
    head: list
    rows: list
    coordinates: list
    lines: list
    formats: list = field(default_factory=list)

    def __post_init__(self):
        width = len(self.head)
        if not (1 <= len(self.rows) <= MAX_ROWS and 2 <= width <= MAX_COLS):
            raise ValueError("Table dimensions exceed this reader's complete-table limits")
        if len({operation.norm(v) for v in self.head}) != width or any(
            not v.strip() or len(v.encode()) > 96 for v in self.head
        ):
            raise ValueError("Ambiguous column labels")
        if len(self.coordinates) != 1 + len(self.rows) or len(self.lines) != len(self.coordinates):
            raise ValueError("Incomplete original coordinate inventory")
        if any(len(r) != width for r in [self.head, *self.rows, *self.coordinates]):
            raise ValueError("Ragged table")
        if any(
            not any(v.strip() for v in r) or operation.norm(r[0]) in {"total", "subtotal", "grand total"}
            for r in self.rows
        ):
            raise ValueError("Empty row or ambiguous aggregate row")
        header_key = [operation.norm(v) for v in self.head]
        if any([operation.norm(v) for v in row] == header_key for row in self.rows):
            raise ValueError("Repeated header inside physical data rows")
        if any(len(v.encode()) > MAX_CELL_BYTES for r in self.rows for v in r):
            raise ValueError("Operand value exceeds the bounded proof viewer")
        self.id = "t." + sha256(f"{self.doc}\0{self.revision}\0{self.place}\0{self.lines}".encode()).hexdigest()[:32]
        self.data = operation.Table(self.revision, self.head, self.rows, "", {})

    def offer(self):
        action = dict(
            tool="calculate_table",
            table=self.id,
            revision=self.revision,
            source=self.place,
            columns=self.head,
            dataRows=len(self.rows),
        )
        if self.formats:
            action["unsupportedFormattedColumns"] = self.formats
        return action


def office_tables(doc, rec, lines, raw):
    if rec["kind"] == "word":
        original = Document(io.BytesIO(raw))
        blocks = defaultdict(list)
        for loc in rec["lines"]:
            if loc["kind"] == "tableRow":
                blocks[loc["table"]].append(loc)
        for ordinal, addresses in blocks.items():
            native = original.tables[ordinal - 1]
            if len(native.rows) != len(addresses):
                continue
            cells = []
            coords = []
            positions = []
            for j, (row, loc) in enumerate(zip(native.rows, addresses, strict=True), 1):
                vals = [c.text for c in row.cells]
                if (
                    loc["row"] != j
                    or loc["role"] != ("header" if j == 1 else "data")
                    or native_line(vals) != lines[loc["line"] - 1]
                    or len(vals) != len(loc["cells"])
                ):
                    break
                cells.append(vals)
                positions.append(loc["line"])
                coords.append([f"T{ordinal}R{j}C{c['column']}" for c in loc["cells"]])
            else:
                try:
                    yield SourceTable(
                        doc,
                        rec["file"],
                        rec["sourceSHA256"],
                        f"Word table {ordinal}",
                        cells[0],
                        cells[1:],
                        coords,
                        positions,
                    )
                except ValueError:
                    continue
        return
    if rec["kind"] != "worksheet" or rec["selection"] != "complete" or rec["selectedRows"] != rec["availableRows"]:
        return
    if rec["sheetState"] != "visible" or rec["hiddenRows"] or rec["hiddenColumns"]:
        return
    grid = [
        (n, r + n - lo, left, right, role)
        for lo, hi, r, left, right, role, _ in rec["ranges"]
        if role in ("header", "data")
        for n in range(lo, hi + 1)
    ]
    if len(grid) != rec["availableRows"] + 1 or len(grid) > MAX_ROWS + 1:
        return
    first, row, left, right, _ = grid[0]
    if right - left + 1 > MAX_COLS:
        return
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
    try:
        sheet = workbook[rec["sheet"]]
        original = sheet.iter_rows(min_row=row, max_row=row + rec["availableRows"], min_col=left, max_col=right)
        cells = []
        coords = []
        positions = []
        formats = set()
        for j, (source, g) in enumerate(zip(original, grid, strict=True)):
            n, r, first_col, last_col, role = g
            if r != row + j or (first_col, last_col) != (left, right) or role != ("header" if j == 0 else "data"):
                return
            vals = [typed_display(c) for c in source]
            if native_line(vals) != lines[n - 1]:
                return
            for k, c in enumerate(source):
                if type(c.value) in (int, float) and not SIMPLE_FORMAT.fullmatch(c.number_format or "General"):
                    formats.add(k)
            cells.append(vals)
            positions.append(n)
            coords.append([get_column_letter(col) + str(r) for col in range(left, right + 1)])
        # A formatted numeric value may have a percent, currency, date or padded identifier presentation.
        # Leave its raw row openable for reading, while declining arithmetic or predicates on that column.
        yield SourceTable(
            doc, rec["file"], rec["sourceSHA256"], sheet.title, cells[0], cells[1:], coords, positions, sorted(formats)
        )
    finally:
        workbook.close()


def markdown_row(line):
    if not line.startswith("|") or not line.endswith("|"):
        raise ValueError("Incomplete explicit pipe row")
    # Reject inline formatting and escapes whose rendered value could differ from the literal.
    if any(x in line for x in ("\\", "`", "<", "[", "*")):
        raise ValueError("Ambiguous Markdown cell syntax")
    vals = []
    spans = []
    pos = 1
    for raw in line[1:-1].split("|"):
        leading = len(raw) - len(raw.lstrip())
        value = raw.strip()
        vals.append(value)
        spans.append((pos + leading, pos + leading + len(value)))
        pos += len(raw) + 1
    return vals, spans


def markdown_tables(doc, rec, lines):
    visible = structure_lines(lines)
    i = 0
    while i < len(lines):
        if not visible[i].lstrip().startswith("|"):
            i += 1
            continue
        start = i
        while i < len(lines) and visible[i].lstrip().startswith("|"):
            i += 1
        # A band of pipe-like lines forms the complete table or no action; never accept a good prefix.
        if i - start < 3:
            continue
        try:
            parsed = [markdown_row(line) for line in lines[start:i]]
            cells = [v for v, _ in parsed]
            if len(cells[0]) != len(cells[1]) or not all(DIVIDER.fullmatch(v) for v in cells[1]):
                continue
            if any(all(DIVIDER.fullmatch(v) for v in row) for row in cells[2:]):
                continue
            # A neighboring pipe-free prose row containing a pipe can be a continuation with missing edge pipes.
            if any(0 <= k < len(lines) and "|" in visible[k] for k in (start - 1, i)):
                continue
            locs = [start + 1, *range(start + 3, i + 1)]
            coordinates = [[f"L{n}@{a}:{b}" for a, b in parsed[n - start - 1][1]] for n in locs]
            yield SourceTable(
                doc,
                rec["file"],
                rec["sourceSHA256"],
                f"Markdown lines {start + 1}–{i}",
                cells[0],
                cells[2:],
                coordinates,
                locs,
            )
        except ValueError:
            continue


def tables(doc, rec, lines, raw):
    if sha256(raw).hexdigest() != rec["sourceSHA256"]:
        raise ValueError("Source changed while installing tables")
    if rec["kind"] == "lines" and rec["allowStructure"]:
        original = raw.decode("utf-8-sig").splitlines()
        if original != lines:
            raise ValueError("Markdown projection differs from original")
        return list(markdown_tables(doc, rec, lines))
    try:
        return list(office_tables(doc, rec, lines, raw))
    except ValueError:
        # The original reader can still return prose and its supported reading actions.
        return []
