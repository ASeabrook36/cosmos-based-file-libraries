"""Bind format-specific structure to disjoint offsets in an existing, unmodified Unicode reading view."""

import re
from collections import Counter
from dataclasses import dataclass

from demo.library_transfer.claim_evidence.page import Cell, row_labels

SENTENCE = re.compile(r"(?<=[.!?])(?:[\x22\u201d\u2019\x27)]*)\s+(?=[\(\[\x22\x27\u201c\u2018]*[A-Z0-9])")
MARKER = re.compile(r"^\s*(?:[-*•▪]|\d{1,3}[.)]|\([a-z0-9]{1,3}\))\s+")
ABBREV = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|Prof|Fig|Eq|No|vs|e\.g|i\.e)\.$|(?:\b[A-Z]\.){1,4}$")


@dataclass
class Mark:
    start: int
    end: int
    kind: str
    origin: str
    depth: int = 0
    parents: tuple = ()
    path: tuple = ()


class Binding:
    def __init__(self, doc, title, text):
        self.doc, self.title, self.text = doc, title, text
        self.marks = []
        self.rows = []
        self.skipped = Counter()

    def add(self, a, b, kind, origin, depth=0, parents=(), path=()):
        assert 0 <= a <= b <= len(self.text), (self.doc, a, b)
        while a < b and self.text[a].isspace():
            a += 1
        while b > a and self.text[b - 1].isspace():
            b -= 1
        if a == b:
            return None
        self.marks.append(Mark(a, b, kind, origin, depth, tuple(p for p in parents if p is not None), tuple(path)))
        return (a, b)

    def grid(self, role, rows):
        # Each source-native row is a list of (start, end, is_header, physical_column).
        header = {}
        for line, row in enumerate(rows):
            if not row:
                continue
            typed = [(pos, a, b, h) for a, b, h, pos in row if self.text[a:b].strip()]
            if not typed:
                continue
            self.rows.append(dict(start=row[0][0], end=row[-1][1], source=role, row=line, columns=len(row)))
            current = {}
            items = [Cell(str(col), line, col, col + 1, line + 1, h, True) for col, _, _, h in typed]
            band = all(h for _, a, b, h in typed)
            for c, (col, a, b, h) in zip(items, typed, strict=True):
                if (a, b) in current.values():
                    raise ValueError("Duplicated native cell span")
                prior = [header[col]] if col in header else []
                if not band and prior:
                    prior.extend(current[int(k)] for k in row_labels(items, c, True))
                cell = self.add(a, b, "header_cell" if h else "cell", role, parents=prior)
                if cell:
                    current[col] = cell
            if band:
                header = dict(current)

    def sentences(self, a, b):
        cursor = a
        for line in self.text[a:b].splitlines(keepends=True):
            lo = cursor
            cursor += len(line)
            trimmed = line.rstrip("\r\n")
            stop = lo + len(trimmed)
            if not any(ch.isalnum() for ch in trimmed):
                continue
            if MARKER.match(trimmed):
                self.add(lo, stop, "list_item", "literal list marker")
                continue
            last = lo
            for match in SENTENCE.finditer(trimmed):
                if ABBREV.search(trimmed[max(0, match.start() - 12) : match.start()]):
                    continue
                end = lo + match.start() + len(match.group().rstrip())
                self.add(last, end, "sentence", "printed sentence")
                last = lo + match.end()
            self.add(last, stop, "sentence", "printed sentence")

    def build(self):
        source = sorted(self.marks, key=lambda s: (s.start, s.end))
        preceding = 0
        for mark in source:
            assert preceding <= mark.start, (self.doc, preceding, mark)
            self.sentences(preceding, mark.start)
            preceding = mark.end
        self.sentences(preceding, len(self.text))
        marks = sorted(self.marks, key=lambda m: (m.start, m.end))
        levels = []
        elements = {}
        units = []
        lookup = {}
        old = 0
        for i, m in enumerate(marks):
            assert old <= m.start < m.end
            old = m.end
            ident = "title" if m.kind == "title" else f"{m.kind}_{i}"
            assert ident not in elements and (m.start, m.end) not in lookup
            elements[ident] = dict(start=m.start, end=m.end, kind=m.kind, origin=m.origin)
            lookup[m.start, m.end] = ident
            if m.kind == "title":
                continue
            if m.kind == "section":
                while levels and (
                    levels[-1][0] >= m.depth
                    or (m.path and levels[-1][2] and m.path[: len(levels[-1][2])] != levels[-1][2])
                ):
                    levels.pop()
                levels.append((m.depth, ident, m.path))
                continue
            ctx = [h for _, h, _ in levels] + [lookup[p] for p in m.parents]
            units.append(dict(body=[ident], context=list(dict.fromkeys(ctx)), kind=m.kind))
        return dict(
            document=self.doc,
            title=self.title,
            text=self.text,
            elements=elements,
            units=units,
            rows=self.rows,
            skipped=dict(self.skipped),
        )


def cell_row(start, values, header):
    row = []
    pos = start
    for i, v in enumerate(values):
        row.append((pos, pos + len(v), header[i], i))
        pos += len(v) + 3
    return row


def locate_parts(parts, text):
    assert "\n\n".join(parts) == text
    pos = 0
    spans = []
    for p in parts:
        spans.append((pos, pos + len(p)))
        pos += len(p) + 2
    return spans
