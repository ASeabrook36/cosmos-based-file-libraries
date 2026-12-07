"""Issue verifiable local header qualifications from authored, bounded spreadsheet geometry."""

import calendar
import re
from datetime import date
from numbers import Number

MONTHS = {s.casefold() for series in (calendar.month_name, calendar.month_abbr) for s in series if s}


def typed_compatible(label, data):
    """None = too little evidence or no simple scalar contract, False = high-confidence mismatch."""
    name = str(label).strip().casefold()
    if name not in {"year", "month", "quarter"}:
        return None
    values = [v for v in data if v is not None and str(v).strip()]
    if len(values) < 3:
        return None

    def matches(v):
        if isinstance(v, date):
            return True
        s = str(v).strip().casefold()
        if name == "year":
            return bool(re.fullmatch(r"(?:18|19|20|21)\d{2}", s))
        if name == "month":
            return s in MONTHS or bool(re.fullmatch(r"(?:0?[1-9]|1[0-2]|(?:19|20)\d\d[-/](?:0?[1-9]|1[0-2]))", s))
        return bool(re.fullmatch(r"(?:q(?:uarter)?\s*)?[1-4]", s))

    p = sum(matches(v) for v in values) / len(values)
    return True if p >= 0.75 else False if p <= 0.25 else None


def label_like(v):
    if isinstance(v, date):
        return True
    if isinstance(v, Number):
        return float(v).is_integer() and 1800 <= v <= 2199
    return (
        isinstance(v, str)
        and 0 < len(v.strip()) <= 90
        and not re.match(r"^\s*(notes?\b|sources?\b|https?://|=)", v, re.I)
    )


def numeric(v):
    return isinstance(v, Number) and not isinstance(v, bool)


def nonempty(v):
    return v is not None and str(v).strip() != ""


class NativeSheet:
    def __init__(self, sheet):
        self.sheet = sheet
        self.cells = {(c.row, c.column): c for c in sheet._cells.values() if nonempty(c.value)}
        self.rows = {}
        for (r, c), cell in self.cells.items():
            self.rows.setdefault(r, {})[c] = cell.value
        self.merges = {str(m): m for m in sheet.merged_cells.ranges}
        self.bands = {}
        for rg in self.merges.values():
            if rg.min_row == rg.max_row and rg.max_col > rg.min_col:
                self.bands.setdefault(rg.min_row, []).append(rg)

    def value(self, r, c):
        return self.rows.get(r, {}).get(c)

    def interpret(self, span, target, revision):
        m = self.merges.get(span)
        if m is None or m.min_row != m.max_row or not 2 <= m.max_col - m.min_col + 1 <= 48:
            return None
        r, c = target
        top, left, right = m.min_row, m.min_col, m.max_col
        parent = self.value(top, left)
        if not (top + 2 <= r <= top + 32 and left < c <= right and label_like(parent) and numeric(self.value(r, c))):
            return None
        peer = any(
            m2 != m
            and label_like(self.value(top, m2.min_col))
            and (0 <= m2.min_col - right - 1 <= 2 or 0 <= left - m2.max_col - 1 <= 2)
            for m2 in self.bands.get(top, [])
        )
        outside = sum(label_like(v) for col, v in self.rows[top].items() if col < left or col > right)
        if not peer and outside < 2:
            return None
        children = {j: self.value(top + 1, j) for j in range(left, right + 1) if label_like(self.value(top + 1, j))}
        if len({str(v).strip() for v in children.values()}) < 2 or c not in children:
            return None
        if any(not any(left <= j <= right for j in self.rows.get(i, {})) for i in range(top + 1, r)):
            return None
        if not any(i >= top + 2 and numeric(self.value(i, c)) for i in (r - 1, r + 1)):
            return None
        samples = [self.value(i, c) for i in range(top + 2, min(r + 3, top + 33))]
        if typed_compatible(parent, samples) is False or typed_compatible(children[c], samples) is False:
            return None
        anchor = self.cells[top, left]
        child = self.cells[top + 1, c]
        value = self.cells[r, c]
        return dict(
            revision=revision,
            sheet=self.sheet.title,
            merge=span,
            anchor=anchor.coordinate,
            header=str(parent),
            child=child.coordinate,
            childText=str(children[c]),
            cell=value.coordinate,
            value=str(value.value),
        )

    def reopen(self, receipt, revision):
        if receipt.get("revision") != revision or receipt.get("sheet") != self.sheet.title:
            return False
        span = receipt.get("merge")
        if span not in self.merges:
            return False
        cell = self.sheet[receipt["cell"]]
        generated = self.interpret(span, (cell.row, cell.column), revision)
        return generated == receipt
