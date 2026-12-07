"""Recognize unambiguous whole dates in authored register columns for retrieval ranking."""

import calendar
import re
from datetime import date

MONTH = {s.lower(): i for i in range(1, 13) for s in (calendar.month_name[i], calendar.month_abbr[i])}
NAMES = "|".join(sorted(MONTH, key=len, reverse=True))
DATE_TEXT = re.compile(
    rf"(?<!\w)(?:(\d{{4}})-(\d{{2}})-(\d{{2}})|(\d{{1,2}})\s+({NAMES})\.?\s+(\d{{4}})|"
    rf"({NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?[,]?\s+(\d{{4}}))(?!\d)",
    re.I,
)
START = re.compile(r"\b(?:from|start|begin|effective|commencement)\b", re.I)
END = re.compile(r"^\s*to\s*$|\b(?:through|until|end|ending|expires?|expiry|expiration)\b", re.I)


def dates(text):
    values = []
    for m in DATE_TEXT.finditer(text):
        if m[1]:
            year, month, day = int(m[1]), int(m[2]), int(m[3])
        elif m[4]:
            year, month, day = int(m[6]), MONTH[m[5].lower()], int(m[4])
        else:
            year, month, day = int(m[9]), MONTH[m[7].lower()], int(m[8])
        try:
            values.append(date(year, month, day).toordinal())
        except ValueError:
            continue
    return values


def interval(headers, cells):
    start, end = None, None
    for header, cell in zip(headers, cells, strict=True):
        day = dates(cell)
        if not day:
            continue
        if START.search(header):
            start = day[0]
        if END.search(header):
            end = day[-1]
        if re.search(r"\b(?:period|dates|window|range)\b", header, re.I):
            if len(day) == 2:
                start, end = day
            elif START.search(cell):
                start = day[0]
            elif END.search(cell):
                end = day[0]
    return (start, end) if start is None or end is None or start <= end else (None, None)


def proximity(bounds, requested):
    """Tie-break same-identity rows. Never remove alternative clocks, versions or status."""
    start, end = bounds
    if requested and (start is not None or end is not None):
        for day in requested:
            if (start is None or day >= start) and (end is None or day <= end):
                return (0, min(abs(day - bound) for bound in (start, end) if bound is not None))
    return (1, 0)
