"""Match a printed locality or identifier only in hash-bound, flat native worksheet rows."""

from __future__ import annotations

import gzip
import json
import re
from bisect import bisect_right
from calendar import month_abbr, month_name
from collections import defaultdict
from dataclasses import dataclass

from .indexed_library_mcp import POLICY
from .native_key_records import cells
from .native_source import sha
from .section_discovery import SourceDocument
from .table_lookup import normal
from .table_search import FISCAL, fiscal_years
from .worksheet_grid_mcp import label_hits, words

LOCALITY = {"city", "town", "municipality", "destination", "locality", "city name", "town name", "destination name"}
REGION = {"state", "province", "territory", "state code", "province code", "region"}
FISCAL_COLUMN = {"fy", "fiscalyear"}
IGNORED_FIELD = LOCALITY | REGION | {"name", "date", "id", "value", "number", "description", "year", "code"}
TABULAR = re.compile(r"\b(?:workbooks?|worksheets?|spreadsheets?|tables?|schedules?|registers?)\b", re.I)
NEGATION = re.compile(
    r"\b(?:exclud\w*|other than|instead of|except|do not use|ignore|"
    r"not (?:a |an |the )?(?:zip|postal|key|identifier))\b",
    re.I,
)
LOCATION_LEAD = set(
    (
        "for in of at to from about near around compare and or with covering does is was which what named "
        "city town destination locality up lookup find show search within including list under versus vs between the"
    ).split()
)
MONTH_WORDS = {m.casefold() for m in (*month_name, *month_abbr) if m}
MEASURES = {"rate", "amount", "cost", "price", "fee", "charge", "total", "maximum", "minimum", "count"}
PLACE_SUFFIX = re.compile(
    r"\s+(?:county|parish|district|station|borough|heights|beach|harbou?r|springs|city|town(?:ship)?|"
    r"hills|park|bay|cent(?:er|re)|falls)\b",
    re.I,
)
FISCAL_WORDS = re.compile(r"\bfiscal\s+years?\s+(\d{4})\b", re.I)
YEAR_PAIR = re.compile(
    r"\b(?:fy|fiscal years?)\s*['’-]?(\d{4})\s*(and|or|vs\.?|versus|[–—/-]|to|through)\s*(?:fy\s*)?(\d{4})\b", re.I
)


def years_in(text):
    years = fiscal_years(text) | {int(x) for x in FISCAL_WORDS.findall(text)}
    for first, join, last in YEAR_PAIR.findall(text):
        start, end = int(first), int(last)
        if join.lower() in {"–", "—", "-", "/", "to", "through"}:
            years.update(range(min(start, end), max(start, end) + 1))
        else:
            years.update((start, end))
    return years


def header_name(label):
    return normal(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label))


def aligned_region(query, label, known_regions):
    """Only a region immediately following the locality constrains it. Retain multiple explicitly named scopes."""
    phrase = r"[^\w]+".join(re.escape(w) for w in label)
    region_names = sorted((re.escape(r) for r in known_regions if r), key=len, reverse=True)
    region_pattern = "|".join(region_names) or r"(?!)"
    selected = set()
    matched = False
    for m in re.finditer(r"(?<!\w)" + phrase + r"(?!\w)", query, re.I):
        before = re.search(r"([^\W\d_]+)\s+$", query[: m.start()])
        tail = query[m.end() :]
        if (before and normal(before[1]) not in LOCATION_LEAD) or PLACE_SUFFIX.match(tail):
            continue
        matched = True
        comma = re.match(r"\s*,\s*(" + region_pattern + r")(?!\w)", tail, re.I)
        qualified = re.match(r"\s*(?:,\s*|\s+)([A-Z]{2})(?!\w)", tail)
        unknown = re.match(r"\s*,\s*([a-z]{2})(?!\w)", tail)
        named = re.match(r"\s*,\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", tail)
        within = re.match(
            r"\s+(?:in|within)\s+(?:(?:the\s+)?(?:state|province|region|territory)\s+of\s+)?"
            r"([A-Z]{2}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?!\w)",
            tail,
        )
        if comma and not (comma[1] in {"as", "in", "or"} and re.match(r"\s+\w", tail[comma.end() :])):
            selected.add(normal(comma[1]))
        elif qualified:
            selected.add(normal(qualified[1]))
        elif unknown and unknown[1] not in {"an", "as", "at", "by", "if", "in", "is", "of", "on", "or", "to"}:
            selected.add(unknown[1])
        elif named and named[1].casefold() not in {"what", "which", "how", "who", "where", "when"}:
            selected.add(normal(named[1]))
        elif within and normal(within[1]) not in MONTH_WORDS and not re.match(r"[^,?!;]{0,60}\.xlsx\b", tail, re.I):
            selected.add(normal(within[1]))
        else:
            # An independently unqualified occurrence also permits every region.
            return set()
    return selected if matched else None


@dataclass
class Sheet:
    name: str
    profile: dict
    document: SourceDocument
    header: int
    labels: list[str]
    preamble: set[int]
    ranges: list
    starts: list[int]
    locality: list[int]
    regions: list[int]
    fiscal: list[int]
    years: set[int]
    fields: set[tuple[str, ...]]

    def mentions_field(self, query_words, query, label):
        measure_request = bool(TABULAR.search(query)) or any(t.rstrip("s") in MEASURES for t in query_words)
        for field in self.fields:
            forms = {field}
            if len(field) > 1 and field[-1] in MEASURES and measure_request:
                forms.add(field[:-1])
            for form in forms:
                if form == label or (len(form) == 1 and form[0] in MONTH_WORDS and not measure_request):
                    continue
                if any(query_words[i : i + len(form)] == form for i in range(len(query_words) - len(form) + 1)):
                    return True
        return False

    def geometry(self, line):
        i = bisect_right(self.starts, line) - 1
        if i < 0 or line > self.ranges[i][1]:
            raise ValueError("Row is outside the verified native data range")
        lo, _, native, left, right, *_ = self.ranges[i]
        return native + line - lo, left, right

    def in_year(self, row, requested):
        if not requested:
            return True, set()
        ys = self.years | {int(row[c]) for c in self.fiscal if re.fullmatch(r"(?:19|20|21)\d\d", row[c])}
        # A conflicting or undated edition cannot safely narrow this question to a subset.
        return (None if len(ys) != 1 else bool(ys & requested)), ys


def read_sheet(base, name, meta, original, owner):
    path = base / (name + ".json.gz")
    content = path.read_bytes()
    doc = owner.document
    if sha(content) != meta["mapSHA256"] or doc.sha256 != meta["sha256"]:
        raise ValueError("Stale flat worksheet snapshot or coordinate map")
    p = json.loads(gzip.decompress(content))
    if (p["file"], p["sourceSHA256"], p["snapshot"], p["snapshotSHA256"], p["kind"], p["lineCount"]) != (
        meta["source"],
        original["sha256"],
        name,
        doc.sha256,
        "worksheet",
        len(doc.lines),
    ):
        raise ValueError("Native worksheet coordinate identity mismatch")
    headers = [r for r in p["ranges"] if r[5] == "header"]
    if len(headers) != 1 or headers[0][0] != headers[0][1]:
        raise ValueError("Expected a single printed native header row")
    head = headers[0]
    labels = cells(doc.lines[head[0] - 1])
    if len(labels) != head[4] - head[3] + 1:
        raise ValueError("Native header width mismatch")
    ranges = [r for r in p["ranges"] if r[5] == "data"]
    previous = head[0]
    for lo, hi, _, left, right, *_ in ranges:
        if not previous < lo <= hi <= len(doc.lines) or (left, right) != (head[3], head[4]):
            raise ValueError("Invalid native row geometry")
        previous = hi
    if sum(r[1] - r[0] + 1 for r in ranges) != p["selectedRows"]:
        raise ValueError("Native data count mismatch")
    preamble = {
        n for lo, hi, *_, role, _ in p["ranges"] if role in {"title", "context", "header"} for n in range(lo, hi + 1)
    }
    title = " ".join(doc.lines[r[0] - 1] for r in p["ranges"] if r[5] == "title")
    names = [header_name(label) for label in labels]
    locality = [i for i, h in enumerate(names) if h in LOCALITY]
    regions = [i for i, h in enumerate(names) if h in REGION]
    fiscal = [i for i, h in enumerate(names) if h.replace(" ", "") in FISCAL_COLUMN]
    fields = set()
    for i, h in enumerate(names):
        if i not in (*locality, *regions, *fiscal) and h not in IGNORED_FIELD:
            # A restated request can omit an edition prefix from a printed field such as "FY26 Lodging Rate".
            field = words(FISCAL.sub(" ", h))
            if field:
                fields.add(field)
    return Sheet(
        name,
        p,
        doc,
        head[0],
        labels,
        preamble,
        ranges,
        [r[0] for r in ranges],
        locality,
        regions,
        fiscal,
        years_in(title + " " + " ".join(labels)),
        fields,
    )


class NativeRows:
    def __init__(self, server):
        self.sheets = {}
        self.labels = defaultdict(set)
        self.locations = defaultdict(list)
        self.region_names = set()
        base = server.corpus.parent / "provenance"
        if not (base / "manifest.json").is_file():
            return
        manifest = json.loads((base / "manifest.json").read_bytes())
        if manifest.get("schema") != "fli.native-library.v1":
            return
        for name, meta in manifest["snapshots"].items():
            if meta["kind"] != "worksheet" or (name, 1) not in server.owners:
                continue
            sheet = read_sheet(base, name, meta, manifest["originals"][meta["source"]], server.owners[name, 1])
            self.sheets[name] = sheet
            if not sheet.locality:
                continue
            for lo, hi, *_ in sheet.ranges:
                for n in range(lo, hi + 1):
                    row = cells(sheet.document.lines[n - 1])
                    if len(row) != len(sheet.labels):
                        raise ValueError("Native row width differs from its header")
                    self.region_names.update(normal(row[c]) for c in sheet.regions if row[c])
                    for col in sheet.locality:
                        label = words(row[col])
                        if label and len(label) <= 8 and any(len(t) >= 3 and t.isalpha() for t in label):
                            self.labels[label[0]].add(label)
                            self.locations[label].append((name, n))

    def named_books(self, query):
        q = normal(query)
        books = {normal(s.profile["file"]) for s in self.sheets.values()}
        found = set()
        for book in sorted(books, key=len, reverse=True):
            pattern = r"(?<![\w.-])" + re.escape(book) + r"(?:\.md)?(?![\w-]|\.\w)"
            if re.search(pattern, q):
                found.add(book)
                q = re.sub(pattern, " ", q)
        return None if re.search(r"\.xlsx\b", q) else found

    def by_locality(self, query, named, years):
        if POLICY.search(query) or NEGATION.search(query):
            return set()
        labels = label_hits(query, self.labels)
        result = set()
        q = words(query)
        generic = bool(
            years and TABULAR.search(query) and re.search(r"\b(rows?|records?|entr(?:y|ies))\b", query, re.I)
        )
        for label in labels:
            regions = aligned_region(query, label, self.region_names)
            if regions is None or regions - self.region_names:
                continue
            eligible = {}
            selected, seen_regions = set(), set()
            for name, line in self.locations[label]:
                sheet = self.sheets[name]
                if named and normal(sheet.profile["file"]) not in named:
                    continue
                if name not in eligible:
                    eligible[name] = named or generic or sheet.mentions_field(q, query, label)
                if not eligible[name]:
                    continue
                row = cells(sheet.document.lines[line - 1])
                row_regions = {normal(row[i]) for i in sheet.regions}
                if regions and not regions.intersection(row_regions):
                    continue
                seen_regions.update(row_regions)
                selected.add((name, line))
            if regions <= seen_regions:
                result.update(selected)
        return result

    def by_key(self, keys, fields, value, named):
        result = set()
        for hit in keys.postings.get(value, ()):
            line, header = keys.index.rows[hit.row]
            name, n = line.key
            sheet = self.sheets.get(name)
            if not sheet or (named and normal(sheet.profile["file"]) not in named):
                continue
            if header.number == sheet.header and normal(sheet.labels[hit.column]) in fields:
                sheet.geometry(n)
                if normal(cells(sheet.document.lines[n - 1])[hit.column]) == value:
                    result.add((name, n))
        return result

    def scoped(self, locations, years):
        selected, present = [], set()
        for name, line in sorted(locations):
            sheet = self.sheets[name]
            match, ys = sheet.in_year(cells(sheet.document.lines[line - 1]), years)
            if match is None:
                return []
            if match:
                selected.append((sheet, line))
                present.update(ys)
        return selected if years <= present else []
