"""Interpret explicit version and source constraints without benchmark categories or answers."""

import calendar
import re
from collections import defaultdict
from datetime import date

from .materials import ordinal

NUMBER = re.compile(r"(?<![\w.])(?:go|v)?(\d+(?:\.\d+)+(?:[-.]?(?:a|b|rc|alpha|beta)\d+)?)(?![\w.])", re.I)
ISO = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
STRUCT = re.compile(r"\b(part|schedule)\s+([0-9]+[a-z]*)\b")
LIST = re.compile(
    r"\b(?:latest|earliest|oldest|newest)\s+(?:\w+[ -]){0,2}versions?\b|"
    r"\b(?:list|which|what|all|many|available)\b.{0,48}\bversions\b|\bversion\b.{0,45}\bexist\b",
    re.I,
)
CHANGE = re.compile(
    r"\b(?:chang\w*|insert\w*|remov\w*|introduc\w*|added|replace\w*|amend\w*|"
    r"differ\w*|replac\w*|corrected|updated|fixed|first appear\w*)\b",
    re.I,
)
TEMPORAL = re.compile(r"\b(?:when|which version|what version|between|release|version|since|as of|as in force)\b", re.I)
MONTHS = {name.lower(): n for n, name in enumerate(calendar.month_name) if n}
MONTHS.update({name.lower(): n for n, name in enumerate(calendar.month_abbr) if n})
MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))


def normalized(text):
    return " ".join(re.findall(r"[a-z]+|\d+[a-z]*", text.lower()))


def dates(question):
    matches = list(ISO.finditer(question))
    result = [(m.start(), m.group()) for m in matches]
    for pat in (rf"\b(\d{{1,2}})\s+({MONTH})\s+(\d{{4}})\b", rf"\b({MONTH})\s+(\d{{1,2}}),?\s+(\d{{4}})\b"):
        for m in re.finditer(pat, question, re.I):
            a, b, y = m.groups()
            n, month = (int(a), MONTHS[b.lower()]) if a.isdigit() else (int(b), MONTHS[a.lower()])
            try:
                result.append((m.start(), date(int(y), month, n).isoformat()))
            except ValueError:
                continue
    return list(dict.fromkeys(v for _, v in sorted(result)))


def version_values(q, docs):
    found = dates(q)
    if found:
        return found
    choices = list(dict.fromkeys(m[1].lower() for m in NUMBER.finditer(q)))
    if re.search(r"\b(version|release|edition)\b", q, re.I):
        for d in docs:
            v = d["version"].strip().lower()
            if v.isalpha() and len(v) >= 4 and re.search(r"\b" + re.escape(v) + r"\b", q, re.I) and v not in choices:
                choices.append(v)
    return choices


def subject(question, docs):
    q = " " + normalized(question) + " "
    selected = set()
    for cat in {d["category"] for d in docs}:
        words = normalized(cat).split()
        name = " ".join(w for w in words if not w.isdecimal())
        abbr = "".join(w[0] for w in words if w not in {"and", "of", "the"} and w.isalpha())
        if (
            (" " + normalized(cat) + " ") in q
            or (name and " " + name + " " in q)
            or (len(abbr) >= 3 and " " + abbr + " " in q)
        ):
            selected.add(cat)
    ids = [i for i, d in enumerate(docs) if not selected or d["category"] in selected]
    wanted = dict(STRUCT.findall(q))
    if wanted:
        scores = {}
        for i in ids:
            parts = dict(STRUCT.findall(normalized(docs[i]["series"])))
            scores[i] = (
                sum(parts.get(k) == v for k, v in wanted.items())
                if all(k not in parts or parts[k] == v for k, v in wanted.items())
                else -1
            )
        best = max(scores.values(), default=0)
        if best > 0:
            ids = [i for i in ids if scores[i] == best]
    return ids, bool(selected)


def version_groups(docs, ids, values):
    result = []
    for v in values:
        key = ordinal(v)
        matching = [
            i
            for i in ids
            if docs[i]["version"].lower() == v.lower() or (key is not None and ordinal(docs[i]["version"]) == key)
        ]
        if ISO.fullmatch(v):
            by_series = defaultdict(list)
            for i in ids:
                d = docs[i]
                if ISO.fullmatch(d["version"]) and d["version"] <= v:
                    by_series[d["category"], d["series"]].append(i)
            matching = [max(indices, key=lambda i: docs[i]["version"]) for indices in by_series.values()]
        if matching:
            result.append(set(matching))
    return result


def in_requested_interval(docs, a, b, sets):
    if not sets:
        return True
    if len(sets) == 1:
        return b in sets[0]
    if all(a in group or b in group for group in sets):
        return True
    series = (docs[a]["category"], docs[a]["series"])
    bounds = []
    for group in sets:
        local = [ordinal(docs[i]["version"]) for i in group if (docs[i]["category"], docs[i]["series"]) == series]
        if len(local) != 1 or local[0] is None:
            return False
        bounds.append(local[0])
    left, right = ordinal(docs[a]["version"]), ordinal(docs[b]["version"])
    return left is not None and right is not None and min(bounds) <= left < right <= max(bounds)


def intent(question, docs):
    versions = version_values(question, docs)
    inventory = bool(LIST.search(question))
    change = bool(CHANGE.search(question)) and bool(versions or TEMPORAL.search(question))
    return inventory, change, versions
