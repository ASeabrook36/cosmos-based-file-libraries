"""Experimental source-only worksheet hints for explicitly requested calendar observations and periods."""

import argparse
import calendar
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from openpyxl.utils import range_boundaries

from .dated_worksheet_mcp import MAX_ADDITION_BYTES, MAX_BOUND_CELLS
from .section_mcp import Server, encoded, serve
from .worksheet_grid_mcp import ENTRY, WorksheetLibrary, label_hits, words

MONTHS = {name.lower(): n for n in range(1, 13) for name in (calendar.month_name[n], calendar.month_abbr[n])}
MONTHS["sept"] = 9
MONTH = r"(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
YEAR = r"(?:18|19|20|21)\d{2}"
DAY = r"(?:0?[1-9]|[12]\d|3[01])"
SEP = r"(?:\s*,\s*|\s+)"
TOKEN = re.compile(
    rf"(?<![\w$£€])(?:"
    rf"(?P<iso>{YEAR}-\d{{2}}(?:-\d{{2}})?)|"
    rf"(?P<dm>{DAY})(?:st|nd|rd|th)?\s+(?P<dmonth>{MONTH})(?:{SEP}(?P<dy>{YEAR}))?|"
    rf"(?P<month>{MONTH})(?:\s+(?P<mday>{DAY})(?!\d)(?:st|nd|rd|th)?)?(?:{SEP}(?P<my>{YEAR}))?|"
    rf"(?P<year>{YEAR}))(?![\w%])",
    re.I,
)
SINGLE_MONTH_RANGE = re.compile(
    rf"\b({MONTH})\s+({DAY})(?:st|nd|rd|th)?\s*(?:to|through|[-–—])\s*({DAY})(?:st|nd|rd|th)?{SEP}({YEAR})\b", re.I
)
# Publication and vintage clauses locate a workbook; neither supplies an observation date.
PUBLIC = r"(?:vintage|edition|release|publication|published|issued|workbook|file|report(?:ing)? edition|fiscal year|fy)"
EDITION = re.compile(
    rf"\b{PUBLIC}(?:\s+(?:of|in|on|from|dated))?\s*[:-]?\s*(?:(?:{MONTH})\s+(?:{DAY}{SEP})?)?{YEAR}\b|"
    rf"\b{YEAR}(?:\s+(?:and|or)\s+{YEAR})?\s+(?:(?:[A-Za-z]+(?:-[A-Za-z]+)*)\s+){{0,2}}"
    rf"(?:vintages?|editions?|releases?|publications?|workbooks?|files?|tables?|rankings?)\b",
    re.I,
)
NON_DATE = re.compile(rf"\b(?:ticket|voucher|invoice|identifier|code)\s+(?:number\s+)?#?\s*{YEAR}\b", re.I)
SEPARATOR = re.compile(r"\s*(?:to|through|until|[-–—])\s*", re.I)
ANNUAL = re.compile(
    r"\b(?:one[- ]year|(?:one |1 )?year|(?:twelve|12)[- ]months?)\s+(?:ending|ended|to|through)\s*$", re.I
)
START = re.compile(r"\b(?:since|from)\s+(?:the\s+)?$", re.I)
INVALID = re.compile(
    r"\b(?:\d{1,4}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}-\d{1,2}T\d+)|"
    r"\b(?:not|excluding|except|before|after|around|quarter|Q[1-4]|summer|winter|spring|autumn|fall)\b|:\d{2}|"
    r"\b(?:month|week)\s+(?:ending|ended)|\b(?:beginning|end|start)\s+of\s+(?:the\s+)?[A-Za-z]",
    re.I,
)


@dataclass(frozen=True)
class Stamp:
    year: int | None
    month: int | None = None
    day: int | None = None

    def valid(self):
        return (self.day is None and self.month is None) or (
            self.month is not None
            and 1 <= self.month <= 12
            and (self.day is None or 1 <= self.day <= calendar.monthrange(self.year or 2000, self.month)[1])
        )

    def matches(self, actual):
        return (
            self.year == actual.year
            and (self.month is None or self.month == actual.month)
            and (self.day is None or self.day == actual.day)
        )


@dataclass(frozen=True)
class Period:
    kind: str
    first: Stamp
    last: Stamp | None = None


def tokens(s):
    out = []
    for m in TOKEN.finditer(s):
        if m["iso"]:
            parts = [int(n) for n in m["iso"].split("-")]
            stamp = Stamp(*parts)
        elif m["month"] or m["dmonth"]:
            day = m["mday"] or m["dm"]
            year = m["my"] or m["dy"]
            month = MONTHS[(m["month"] or m["dmonth"]).rstrip(".").lower()]
            stamp = Stamp(int(year) if year else None, month, int(day) if day else None)
        else:
            stamp = Stamp(int(m["year"]))
        if not stamp.valid():
            raise ValueError("Invalid calendar date")
        out.append((m.start(), m.end(), stamp))
    return out


def order_key(d):
    return d.year, d.month or 1, d.day or 1


def endpoint_pair(a, b):
    # If just one endpoint names the year, shared-year notation can cross New Year in a range.
    if a.year is None and b.year is not None and a.month and b.month:
        y = b.year - int((a.month, a.day or 1) > (b.month, b.day or 1))
        a = Stamp(y, a.month, a.day)
    if b.year is None and a.year is not None and a.month and b.month:
        y = a.year + int((b.month, b.day or 1) < (a.month, a.day or 1))
        b = Stamp(y, b.month, b.day)
    if a.year is None or b.year is None or not (a.valid() and b.valid()) or order_key(a) > order_key(b):
        return None
    return Period("range", a, b)


def publication_scope(text):
    editions, releases = set(), set()

    def mask(m):
        before = text[: m.start()]
        if re.search(rf"\b{MONTH}\s+(?:{DAY}\s*,?\s*)?$", before, re.I):
            return m[0]
        is_release = re.search(r"\b(?:published|issued|release(?:d)?|publication)\b", m[0], re.I)
        if is_release:
            try:
                releases.update(stamp for _, _, stamp in tokens(m[0]) if stamp.year is not None)
            except ValueError:
                return m[0]
        else:
            editions.update(map(int, re.findall(YEAR, m[0])))
        return " " * len(m[0])

    return EDITION.sub(mask, text), editions, releases


def collect(text, *, header):
    text = SINGLE_MONTH_RANGE.sub(r"\1 \2, \4 to \1 \3, \4", text)
    if INVALID.search(text):
        return []
    text = NON_DATE.sub(" ", publication_scope(text)[0])
    try:
        found = tokens(text)
    except ValueError:
        return []
    if not found:
        return []
    # In a worksheet one axis can print 'as of March 15' above a leaf that prints only '2024', or the reverse.
    if header and len(found) == 2:
        a, b = found
        dates = [v for _, _, v in found if v.year is None and v.month]
        years = [v.year for _, _, v in found if v.year is not None and v.month is None]
        if len(dates) == len(years) == 1 and not SEPARATOR.fullmatch(text[a[1] : b[0]]):
            val = Stamp(years[0], dates[0].month, dates[0].day)
            if not val.valid():
                return []
            found = [(a[0], b[1], val)]
    out = []
    i = 0
    while i < len(found):
        start, stop, d = found[i]
        if i + 1 < len(found):
            next_start, _, e = found[i + 1]
            gap = text[stop:next_start]
            linked = bool(SEPARATOR.fullmatch(gap)) or (
                bool(re.search(r"\bbetween\s*$", text[:start], re.I)) and gap.strip().lower() == "and"
            )
            if linked:
                interval = endpoint_pair(d, e)
                if not interval:
                    return []
                out.append(interval)
                i += 2
                continue
        if d.year is None:
            return []
        prefix = text[:start]
        if ANNUAL.search(prefix):
            out.append(Period("annual", d))
        elif not header and START.search(prefix):
            # A one-ended interval may be used only if its resulting native range is unambiguous.
            out.append(Period("since", d))
        else:
            out.append(Period("point", d))
        i += 1
    if header:
        return out if len(out) == 1 else []
    ends = {p.first for p in out if p.kind == "annual"}
    if len(ends) == 1:
        ending = next(iter(ends))
        out = [Period("range", p.first, ending) if p.kind == "since" else p for p in out]
    return out


def full_year(a, b):
    if not a.month or not b.month:
        return False
    if a.day is None or b.day is None:
        month_distance = (b.year - a.year) * 12 + b.month - a.month
        return a.day is None and b.day is None and month_distance in (11, 12)
    start, end = date(a.year, a.month, a.day), date(b.year, b.month, b.day)
    for last in (end, end + timedelta(days=1)):
        if (start.year + 1, start.month, start.day) == (last.year, last.month, last.day):
            return True
    return False


def applies(want, actual):
    if want.kind == "point":
        return actual.kind == "point" and want.first.matches(actual.first)
    if want.kind == "annual":
        if actual.kind == "annual":
            return want.first.matches(actual.first)
        return actual.kind == "range" and want.first.matches(actual.last) and full_year(actual.first, actual.last)
    if actual.kind != "range" or not want.first.matches(actual.first):
        return False
    return want.kind == "since" or (want.last is not None and want.last.matches(actual.last))


class PreciseWorksheetLibrary(WorksheetLibrary):
    def __init__(self, corpus):
        super().__init__(corpus, "grid_paths")
        self.calendar_columns = {}
        self.publication = {}
        for doc, grid in self.grids.items():
            title_lines = [self.owners[doc, n].document.lines[n - 1] for n in grid["titleRows"]]
            editions = {int(y) for y in re.findall(rf"(?<!\d){YEAR}(?!\d)", grid["workbook"] + " " + grid["worksheet"])}
            for line in title_lines:
                for _, v in ENTRY.findall(line):
                    editions.update(publication_scope(json.loads(v))[1])
            release_dates = set()
            for n in grid["dateRows"]:
                for _, v in ENTRY.findall(self.owners[doc, n].document.lines[n - 1]):
                    release_dates.update(stamp for _, _, stamp in tokens(json.loads(v)) if stamp.year)
            self.publication[doc] = editions, release_dates
            columns = []
            for col, anchors in grid["columnPaths"].items():
                if col == grid["keyColumn"]:
                    continue
                lo, hi = grid["headerRows"]
                spans = [range_boundaries(ref) for ref in anchors]
                if any(sum(top <= row <= end for _, top, _, end in spans) != 1 for row in range(lo, hi + 1)):
                    continue
                labels = [self.cells[doc][a] for a in anchors]
                dates = collect(" ".join(labels), header=True)
                if dates:
                    columns.append((col, anchors, labels, dates[0]))
            self.calendar_columns[doc] = columns

    def search(self, query, *, sections=False):
        packet = super().search(query, sections=sections)
        wants = collect(query, header=False)
        _, editions, releases = publication_scope(query)
        labels = label_hits(query, self.labels)
        if not wants or not labels:
            return packet
        count = size = 0
        source_rows = []
        for src in packet["sources"]:
            doc = src["document"]
            columns = self.calendar_columns.get(doc, [])
            native_editions, native_releases = self.publication.get(doc, (set(), set()))
            if editions and not (editions & native_editions):
                columns = []
            if releases and not any(q.matches(n) for q in releases for n in native_releases):
                columns = []
            chosen = set()
            for want in wants:
                matched = [(col, period) for col, _, _, period in columns if applies(want, period)]
                # A coarse request must not silently choose between genuinely different matching dates.
                if len({p for _, p in matched}) == 1:
                    chosen.update(c for c, _ in matched)
            additions = []
            if chosen:
                grid = self.grids[doc]
                for n in range(src["start_line"], src["end_line"] + 1):
                    label = grid["rowLabels"].get(str(n))
                    if not label or words(label) not in labels:
                        continue
                    printed = dict(ENTRY.findall(self.owners[doc, n].document.lines[n - 1]))
                    for col, anchors, titles, _ in columns:
                        address = f"{col}{n}"
                        if col in chosen and address in printed:
                            additions.append(
                                {
                                    "cell": address,
                                    "value": json.loads(printed[address]),
                                    "rowLabel": label,
                                    "headerCells": anchors,
                                    "printedHeaders": titles,
                                }
                            )
            if additions:
                extra = {"valuesUnderRequestedDates": additions}
                count += len(additions)
                size += len(encoded(extra).encode())
                if count > MAX_BOUND_CELLS or size > MAX_ADDITION_BYTES:
                    return packet
                src = {**src, **extra}
            source_rows.append(src)
        return {**packet, "sources": source_rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--explain")
    a = p.parse_args()
    library = PreciseWorksheetLibrary(a.corpus)
    if a.explain is not None:
        print(encoded(library.search(a.explain)))
    else:
        server = Server(library)
        server.tools = {"search_passages": server.tools["search_passages"]}
        serve(server)


if __name__ == "__main__":
    main()
