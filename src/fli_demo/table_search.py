"""Search native table rows by their original cell values and resolve context at read time."""

from __future__ import annotations

import calendar
import math
import re
import sqlite3
from collections import Counter
from datetime import date

from .section_discovery import QUERY_CHARS, STOP
from .source_context import Line, table_cells
from .source_context_dates import END, START, dates, interval

TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
YEAR = re.compile(r"(?<!\d)((?:19|20|21)\d{2})(?!\d)")
FISCAL = re.compile(r"\bfy\s*['’-]?\s*(\d{2}|\d{4})(?!\d)", re.I)
MONTHS = {
    name.casefold(): i for names in (calendar.month_name, calendar.month_abbr) for i, name in enumerate(names) if i
}
NOISE = frozenset("give tell which does how many could would listed show find file column row amount value".split())
MEASURE = re.compile(r"\b(price|rate|amount|total|cost|count|percent|sum|fee|duration|width|height)\b", re.I)
SCOPE = re.compile(r"\b(year|edition|version|revision|fiscal|validity)\b|fiscalyear", re.I)
IDENTIFIER = re.compile(r"\b(code|zip|id|identifier|key|isbn|number)\b|(?:code|id)$", re.I)
NEXT_DAY = re.compile(r"\b(?:following|next) day\b|\bday after\b", re.I)


def tokens(s):
    return TOKEN.findall(s.casefold())


def fiscal_years(text):
    return {int(d) + (2000 if len(d) == 2 else 0) for d in FISCAL.findall(text)}


def month_day(value):
    """An explicitly printed month and day, optionally with a year."""
    full = dates(value)
    if full:
        d = date.fromordinal(full[0])
        return d.month, d.day
    m = re.fullmatch(r"\s*([a-zA-Z]+)\.?\s+(\d{1,2})\s*", value)
    if m and m[1].casefold() in MONTHS:
        month, day = MONTHS[m[1].casefold()], int(m[2])
        if 1 <= day <= calendar.monthrange(2000, month)[1]:
            return month, day
    return None


def period(headers, cells):
    absolute = interval(headers, cells)
    start = end = None
    for h, v in zip(headers, cells, strict=True):
        if START.search(h):
            start = month_day(v) or start
        if END.search(h):
            end = month_day(v) or end
    return absolute, (start, end)


def in_period(day, absolute, cycle):
    lo, hi = absolute
    if lo is not None and hi is not None:
        return lo <= day.toordinal() <= hi
    a, b = cycle
    if a and b:
        md = day.month, day.day
        return a <= md <= b if a <= b else md >= a or md <= b
    if lo is not None or hi is not None:
        return (lo is None or lo <= day.toordinal()) and (hi is None or day.toordinal() <= hi)
    return None


def as_phrase(text):
    return " " + " ".join(tokens(text)) + " "


class TableIndex:
    """Index each physical row once. Titles, column labels and full source stay on their original nodes."""

    def __init__(self, context, db=None):
        self.db = db if db is not None else sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE row_terms USING fts5(body, tokenize='unicode61')")
        self.db.execute("CREATE VIRTUAL TABLE row_vocab USING fts5vocab(row_terms, row)")
        self.rows, self.headers = {}, {}
        for key, header in context.tables.items():
            section = header.section
            if header.key not in self.headers:
                self.headers[header.key] = table_cells(header.text)
            line = Line(section, key[1])
            cells = table_cells(line.text)
            if len(cells) != len(self.headers[header.key]):
                continue
            rid = self.db.execute("INSERT INTO row_terms(body) VALUES (?)", (" ".join(cells),)).lastrowid
            self.rows[rid] = (line, header)
        self.db.commit()

    def ranked(self, query, limit=12):
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError("Invalid table lookup query")
        query_terms = set(tokens(query)) - STOP - NOISE
        query_terms |= {str(y) for y in fiscal_years(query)}
        if not query_terms:
            return []
        slots = ",".join("?" * len(query_terms))
        freq = dict(self.db.execute(f"SELECT term, doc FROM row_vocab WHERE term IN ({slots})", sorted(query_terms)))
        if not freq:
            return []
        n = len(self.rows)
        weights = {t: math.log((n + 1) / (df + 0.5)) for t, df in freq.items()}
        # Require a discriminating cell value. A match on a common status/month alone cannot bind a row.
        bound = max(8, n // 8)
        rare = sorted((t for t, df in freq.items() if df <= bound), key=lambda t: (-weights[t], t))[:10]
        if not rare:
            return []
        expression = " OR ".join(f'"{t}"' for t in rare)
        # Retrieval is lexical and bounded; no per-query scan of the whole table.
        candidates = self.db.execute(
            "SELECT rowid FROM row_terms WHERE row_terms MATCH ? ORDER BY bm25(row_terms), rowid LIMIT 256",
            (expression,),
        )
        qphrase = as_phrase(query)
        rare_terms = set(rare)
        requested_days = {date.fromordinal(d) for d in dates(query)}
        if len(requested_days) == 1 and NEXT_DAY.search(query):
            first = next(iter(requested_days))
            if first < date.max:
                requested_days.add(date.fromordinal(first.toordinal() + 1))
        requested_editions = fiscal_years(query)
        time_words = set(MONTHS) | {str(v) for d in requested_days for v in (d.year, d.month, d.day)}
        scored = []
        for (rid,) in candidates:
            line, header = self.rows[rid]
            labels = self.headers[header.key]
            cells = table_cells(line.text)
            hits = set(tokens(" ".join(cells))) & weights.keys()
            matches = hits & rare_terms
            identities = {}
            partial_score = 0.0
            for h, cell in zip(labels, cells, strict=True):
                cell_terms = set(tokens(cell))
                if not cell_terms or not (hits & cell_terms - time_words):
                    continue
                if SCOPE.search(h) or START.search(h) or END.search(h) or re.search(r"\bdate\b", h, re.I):
                    continue
                named_column = bool((set(tokens(h)) - STOP - NOISE) & query_terms)
                if MEASURE.search(h) and not named_column:
                    continue
                if all(t.isdecimal() for t in cell_terms) and not (IDENTIFIER.search(h) or named_column):
                    continue
                # Exact names/codes strongly distinguish a requested entity from an incidental mention.
                if as_phrase(cell) in qphrase:
                    identities[frozenset(cell_terms)] = sum(weights.get(t, 0) for t in cell_terms)
                elif any(len(t) >= 4 and t.isalpha() for t in matches & cell_terms):
                    partial_score = max(partial_score, max(weights[t] for t in matches & cell_terms) * 0.5)
            identity_score = sum(identities.values()) or partial_score
            if identity_score <= 0:
                continue
            ctx = " ".join((*line.section.path[1:], *labels))
            yrs = fiscal_years(ctx)
            for h, cell in zip(labels, cells, strict=True):
                if SCOPE.search(h):
                    yrs.update(map(int, YEAR.findall(cell)))
            score = sum(weights[t] for t in hits - time_words) + identity_score * 2
            if requested_editions and yrs:
                score += 4 if yrs & requested_editions else -4
            if requested_days:
                absolute, cycle = period(labels, cells)
                relevant = [in_period(d, absolute, cycle) for d in requested_days]
                if any(v is not None for v in relevant):
                    score += 3 if any(relevant) else -3
                # An explicitly printed effective date qualifies the edition at a boundary.
                # Do not infer a fiscal year start month or an unprinted end date.
                starts = dates(ctx) if re.search(r"\beffective\b", ctx, re.I) else []
                if len(starts) == 1:
                    begun = [d.toordinal() - starts[0] for d in requested_days if d.toordinal() >= starts[0]]
                    score += 3 / (1 + min(begun) / 365) if begun else -3
            scored.append((score, rid, line, header))
        # Prefer coverage of tied matching editions to repeated copies from a single table.
        scored.sort(key=lambda s: (-s[0], s[1]))
        if not scored:
            return []
        floor = scored[0][0] * 0.67
        seen = Counter()
        ranked = []
        for score, rid, line, header in scored:
            if score < floor:
                break
            group = header.key, round(score, 6)
            ranked.append((score, seen[group], rid, line, header))
            seen[group] += 1
        ranked.sort(key=lambda v: (-v[0], v[1], v[2]))
        return [(line, header) for _, _, _, line, header in ranked[:limit]]


def select_rows(index, context, query, selected, covered, limit=4):
    """Attach the original row only together with its own structural scope and labels."""
    accepted = 0
    for line, header in index.ranked(query):
        if line.key in covered or line.key in selected:
            continue
        group = [*context.ancestry[line.section.reference], header, line]
        if context._add(selected, covered, group, "matched_table_row", line.section.reference):
            accepted += 1
        if accepted >= limit:
            break
    return selected
