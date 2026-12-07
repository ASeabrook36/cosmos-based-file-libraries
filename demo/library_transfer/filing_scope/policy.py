"""Resolve literal company and filing identity from a question and an original source catalog."""
import calendar
import re
import unicodedata
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

MODES = {"primary", "issuer", "anyYear", "filename"}
YEAR = r"(?:19|20)\d{2}"
QUARTER = r"(?:q\s*[1-4]|(?:first|second|third|fourth|[1-4](?:st|nd|rd|th)?)\s+quarter)"
FY = r"(?:fy\s*|fiscal\s+year\s*|calendar\s+year\s*|year\s*)?"
PERIOD = rf"(?:{QUARTER}\s*(?:of\s+)?{FY}{YEAR}|{FY}{YEAR}(?:\s*{QUARTER})?)"
FORM = (r"(?:forms?\s+)?(?:10\s*[- ]?\s*[kq]|8\s*[- ]?\s*k)s?\b|"
        r"\b(?:annual|quarterly|current)\s+(?:reports?|filings?)\b|"
        r"\bearnings\s+(?:releases?|reports?|calls?|announcements?)\b")
FILING = rf"(?:{FORM}|\b(?:reports?|filings?)\b)"
FORMS = re.compile(FORM, re.I)
BEFORE = re.compile(rf"(?<!\w)({PERIOD}(?:\s*(?:and|[/,&–-])\s*{PERIOD})*)\s+{FILING}", re.I)
AFTER = re.compile(rf"{FILING}\s+(?:(?:filings?|reports?)\s+)?(?:for|of|covering)\s+(?:the\s+)?({PERIOD}(?:\s*(?:and|[/,&–-])\s*{PERIOD})*)", re.I)
YEARS = re.compile(rf"(?<!\d)({YEAR})(?!\d)")
MONTH = "|".join(sorted({m.lower() for m in (*calendar.month_name, *calendar.month_abbr) if m}, key=len, reverse=True))
DATE = rf"(?:{YEAR}-\d{{1,2}}-\d{{1,2}}|(?:{MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?[,]?\s+{YEAR}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTH})\.?[,]?\s+{YEAR})"
DATED = [re.compile(rf"{FILING}\s+(?:(?:filing|report|release)\s+)?(?:dated|filed|released|published|issued)\s+(?:on\s+)?({DATE})", re.I),
         re.compile(rf"(?<!\w)({DATE})\s+{FILING}", re.I)]
YEAR_ENDED = re.compile(rf"{FILING}\s+for\s+(?:the\s+)?(?:fiscal\s+)?year\s+(?:ended|ending)\s+({DATE})",re.I)
LEGAL_ENDINGS = {"inc", "incorporated", "corp", "corporation", "co", "company", "plc", "ltd", "limited", "llc"}


def words(s):
    return re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", s).casefold().replace("&", " and "))


def key(s):
    return "".join(w for w in words(s) if w != "and")


def names(s):
    tokens = words(s)
    while len(tokens)>1 and tokens[-1] in LEGAL_ENDINGS:
        tokens.pop()
    aliases = {key(s), key(" ".join(tokens))}
    # A visibly capitalized abbreviation in an issuer label can stand alone.
    # An all-uppercase unsegmented filename supplies no shorter spelling.
    leading = re.match(r"^([A-Z]{3,})(?=[a-z]|\s)", s)
    if leading:
        aliases.add(leading[1].lower())
    if "&" in s:
        pieces = [words(part) for part in s.split("&")]
        if len(pieces)==2 and all(part for part in pieces):
            aliases.add(pieces[0][0][0]+"n"+pieces[1][0][0])
    return aliases - {""}


def form(s):
    word = key(s)
    if "10k" in word or "annual" in word:
        return "10K"
    if "10q" in word or "quarterly" in word:
        return "10Q"
    if "8k" in word or "current" in word:
        return "8K"
    if "earnings" in word:
        return "earnings"
    return ""


def quarter_labels(s):
    ordinal = {"first":"1", "second":"2", "third":"3", "fourth":"4"}
    out = set()
    for mention in re.findall(QUARTER, s, re.I):
        number = re.search(r"[1-4]", mention)
        out.add(number[0] if number else ordinal[mention.lower().split()[0]])
    return out


def iso_date(text):
    s = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b|[.,]", "", text.lower()).strip()
    if "-" in s:
        parts = [int(x) for x in s.split("-")]
    else:
        parts_s = s.split()
        if not parts_s[0].isdigit():
            parts_s[0], parts_s[1] = parts_s[1], parts_s[0]
        month = next((i for i in range(1,13) if parts_s[1] in
                      (calendar.month_name[i].lower(),calendar.month_abbr[i].lower())), None)
        if month is None:
            return None
        parts = [int(parts_s[2]),month,int(parts_s[0])]
    try:
        return date(*parts).isoformat()
    except ValueError:
        return None


def source_fields(record, filename_only):
    stem = record.get("id") or Path(record.get("path","")).stem
    pieces = re.split(r"_(?=(?:19|20)\d{2}|(?:10[QK]|8K)(?:_|$))", stem, maxsplit=1, flags=re.I)
    issuer = pieces[0] if len(pieces)>1 else ""
    attrs = pieces[-1] if len(pieces)>1 else stem
    date_in_id = re.search(rf"({YEAR}[-_]\d{{2}}[-_]\d{{2}})", attrs)
    dated = date_in_id[1].replace("_","-") if date_in_id else ""
    year_in_id = re.match(rf"({YEAR})(?=q[1-4]|_|$)", attrs, re.I)
    source_year = year_in_id[1] if year_in_id else ""
    q = re.search(r"(?:\d|_)Q([1-4])(?:_|$)", attrs, re.I)
    if filename_only:
        company, period, kind = "", source_year, form(attrs)
    else:
        company = str(record.get("company") or "")
        period = str(record.get("period") or source_year)
        kind = form(str(record.get("kind") or "")) or form(attrs)
        dated = str(record.get("date") or dated)
    return issuer, company, kind, period, q[1] if q else "", dated


@lru_cache(maxsize=6)
def registry(rows):
    parent = {}
    def top(k):
        parent.setdefault(k,k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for file_name, catalog, *_ in rows:
        if file_name and catalog:
            parent[top(key(file_name))] = top(key(catalog))
    aliases = defaultdict(set)
    issuers = []
    for file_name, catalog, *_ in rows:
        source_name = catalog or file_name
        group = top(key(source_name))
        issuers.append(group)
        for name in (file_name,catalog):
            if name:
                for alias in names(name):
                    aliases[alias].add(group)
    return list(issuers), dict(aliases)


def detected_issuers(question, aliases):
    plain = unicodedata.normalize("NFKC",question).replace("’","'")
    # "McDonald's" can spell an issuer, whereas "Intel's" can be possessive.
    spellings = {plain.replace("'",""), re.sub(r"'s\b","",plain,flags=re.I)}
    spellings.add(re.sub(r"\b([a-z])\s*(?:&|and)\s*([a-z])\b",r"\1n\2",plain,flags=re.I))
    matched = set()
    for spelling in spellings:
        tokens = [w for w in words(spelling) if w != "and"]
        hits = []
        for i in range(len(tokens)):
            for j in range(i+1,min(len(tokens), i+8)+1):
                ids = aliases.get("".join(tokens[i:j]))
                if ids:
                    hits.append((i,j,ids))
        for i,j,ids in hits:
            if not any(a <= i and b >= j and (a,b)!=(i,j) for a,b,_ in hits):
                matched.update(ids)
    return matched


def resolve(question, docs, mode="primary"):
    """Return matching original manifest positions, or None for the ordinary full-library search."""
    if mode not in MODES:
        raise ValueError(f"Unknown filing scope mode {mode}")
    rows = tuple(source_fields(d, mode=="filename") for d in docs)
    groups, aliases = registry(rows)
    issuers = detected_issuers(question,aliases)
    trace = dict(mode=mode, issuers=sorted(issuers), forms=[], filingYears=[], quarters=[], dates=[],
                 fallback=[], candidates=len(rows))
    if len(issuers) != 1:
        trace["fallback"].append("no named issuer" if not issuers else "ambiguous or multiple issuers")
        return None,trace
    candidates = [i for i,g in enumerate(groups) if g in issuers]
    query = question.replace("–","-").replace("‑","-").replace("’","'")
    if mode != "issuer":
        forms = {form(m[0]) for m in FORMS.finditer(query)} - {""}
        periods = [m[1] for pattern in (BEFORE,AFTER) for m in pattern.finditer(query)]
        years = {y for p in periods for y in YEARS.findall(p)}
        years.update(d[:4] for m in YEAR_ENDED.finditer(query) if (d:=iso_date(m[1])))
        quarters = {q for p in periods for q in quarter_labels(p)}
        dates = {d for pattern in DATED for m in pattern.finditer(query) if (d:=iso_date(m[1]))}
        if mode == "anyYear":
            all_years = set(YEARS.findall(query))
            if len(all_years)==1:
                years=all_years
        for label, col, allowed in (("forms",2,forms),("dates",5,dates),("filingYears",3,years),("quarters",4,quarters)):
            trace[label] = sorted(allowed)
            if not allowed:
                continue
            restricted = [i for i in candidates if rows[i][col] in allowed]
            if restricted:
                candidates = restricted
            else:
                trace["fallback"].append(label+" had no matching document")
    trace["candidates"] = len(candidates)
    return candidates,trace
