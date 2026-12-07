"""Exact lookup of original table rows with an explicit scope, row count and continuation."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from .source_context import source_groups, table_cells
from .table_search import IDENTIFIER, TableIndex, fiscal_years

KEY_FIELD = re.compile(r"\b(postal|postcode|reference|identifier|sku|isbn)\b|postcode|zipcode", re.I)
LITERAL = re.compile(r"(?<!\w)[\w]+(?:[-./][\w]+)*(?!\w)", re.UNICODE)
PAGE_ROWS = 8


def normal(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@dataclass(frozen=True)
class KeyHit:
    row: int
    column: int


class ExactRows:
    def __init__(self, index: TableIndex):
        self.index = index
        self.postings = defaultdict(list)
        self.names = defaultdict(set)
        self.table_refs = {}
        self.by_ref = {}
        self.fields = set()
        for rid, (line, header) in index.rows.items():
            names = index.headers[header.key]
            if header.key not in self.table_refs:
                ref = header.section.reference + f":table:{header.number}"
                self.table_refs[header.key] = ref
                self.by_ref[ref] = header
            cells = table_cells(line.text)
            for col, name in enumerate(names):
                if not (IDENTIFIER.search(name) or KEY_FIELD.search(name)):
                    continue
                self.fields.add(normal(name))
                cell = normal(cells[col])
                if not cell or len(cell) > 100:
                    continue
                self.postings[cell].append(KeyHit(rid, col))
                self.names[cell].add(normal(name))

    def scopes(self, value, field=None, year=None, table=None):
        hits, unscoped = [], 0
        seen = set()
        for hit in self.postings.get(normal(value), ()):
            line, header = self.index.rows[hit.row]
            names = self.index.headers[header.key]
            if field and normal(names[hit.column]) != normal(field):
                continue
            if table and self.table_refs[header.key] != table:
                continue
            if hit.row in seen:
                continue
            seen.add(hit.row)
            if year:
                ys = fiscal_years(" ".join((*line.section.path[1:], *names)))
                for name, cell in zip(names, table_cells(line.text), strict=True):
                    if re.sub(r"\W", "", normal(name)) in ("fiscalyear", "fy") and re.fullmatch(
                        r"(?:19|20|21)\d\d", cell
                    ):
                        ys.add(int(cell))
                if not ys or len(ys) > 1:
                    unscoped += 1
                    continue
                if year not in ys:
                    continue
            hits.append(hit)
        return hits, unscoped

    def key_in_query(self, query):
        words = list(dict.fromkeys(normal(token) for token in LITERAL.findall(query)))
        years = fiscal_years(query)
        selected = []
        for w in words:
            if w not in self.postings:
                continue
            names = self.names[w]
            if len(names) != 1:
                continue
            field = next(iter(names))
            named = bool(re.search(r"(?<!\w)" + re.escape(field) + r"(?!\w)", normal(query)))
            if not named and re.search(r"[$£€]\s*" + re.escape(w) + r"\b", normal(query)):
                continue
            # Preserve leading zeroes. Standalone dates, prices and tiny integers must not pick an ID field.
            if not named and (not any(c.isdigit() for c in w) or len(w) < 4 or re.fullmatch(r"(?:19|20|21)\d\d", w)):
                continue
            if len(self.postings[w]) > 64 and not named:
                continue
            selected.append((field, w))
        if len(selected) != 1:
            return None
        return *selected[0], (next(iter(years)) if len(years) == 1 else None)

    def lookup(self, field, value, context, *, year=None, table=None, offset=0, limit=PAGE_ROWS, expected=None):
        if not isinstance(field, str) or not field.strip() or not isinstance(value, str) or not value.strip():
            raise ValueError("An exact printed key field and cell value are required")
        if (
            type(offset) is not int
            or offset < 0
            or type(limit) is not int
            or not 1 <= limit <= PAGE_ROWS
            or (year is not None and (type(year) is not int or not 1000 <= year <= 9999))
        ):
            raise ValueError("Invalid lookup bounds")
        if normal(field) not in self.fields:
            raise ValueError("Unknown indexed identifier field. Available fields: " + ", ".join(sorted(self.fields)))
        if table is not None and (not isinstance(table, str) or table not in self.by_ref):
            raise ValueError("Unknown or stale table reference")
        hits, unscoped = self.scopes(value, field=field, year=year, table=table)
        locations = [
            (line.section.reference, line.number, hit.column) for hit in hits for line, _ in [self.index.rows[hit.row]]
        ]
        result_id = hashlib.sha256(repr((normal(field), normal(value), year, table, locations)).encode()).hexdigest()
        if (offset or expected is not None) and expected != result_id:
            raise ValueError("Continuation requires the original matched result ID")
        if offset > len(hits):
            raise ValueError("Offset exceeds the number of matched rows")
        page = hits[offset : offset + limit]
        selected = {}
        entries = []
        for hit in page:
            line, header = self.index.rows[hit.row]
            ref = self.table_refs[header.key]
            rows = [*context.ancestry[line.section.reference], header, line]
            for orig in rows:
                selected[orig.key] = (orig, "exact_table_match", ref)
            entries.append(
                {
                    "rowCitation": f"{line.key[0]}:L{line.number}-L{line.number}",
                    "columnsCitation": f"{header.key[0]}:L{header.number}-L{header.number}",
                    "tableReference": ref,
                }
            )
        sources = [begin.section.evidence(begin.number, end) for begin, end, _ in source_groups(selected, set())]
        complete = offset == 0 and len(page) == len(hits) and not unscoped
        next_offset = offset + len(page) if offset + len(page) < len(hits) else None
        return {
            "kind": "source_passages",
            "sources": sources,
            "match": {
                "field": field,
                "value": value,
                "fiscalYear": year,
                "tableReference": table,
                "offset": offset,
                "matchedRows": len(hits),
                "matchesWithoutVerifiedFiscalYear": unscoped,
                "resultId": result_id,
                "scope": "Exact matches in this library's indexed identifier columns",
                "complete": complete,
                "nextOffset": next_offset,
                "rows": entries,
            },
        }

    def bound_values(self, packet):
        """Each value and label is traceable to its original row and the same table's printed column."""
        output = []
        by_doc = {}
        for row in packet["sources"]:
            for n, text in enumerate(row["text"].splitlines(), row["start_line"]):
                by_doc[(row["document"], n)] = text
        for e in packet["match"]["rows"]:
            header = self.by_ref[e["tableReference"]]
            n = int(e["rowCitation"].rsplit("-L", 1)[1])
            cells = table_cells(by_doc[(header.key[0], n)])
            labels = self.index.headers[header.key]
            output.append(
                {
                    "rowCitation": e["rowCitation"],
                    "columnsCitation": e["columnsCitation"],
                    "cells": [
                        {"column": i, "label": h, "value": v}
                        for i, (h, v) in enumerate(zip(labels, cells, strict=True), 1)
                    ],
                }
            )
        return output
