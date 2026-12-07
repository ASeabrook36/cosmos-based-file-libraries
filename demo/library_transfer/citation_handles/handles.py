"""Bind short citations exclusively to the original source fragments shown with each handle."""

import re
from collections import defaultdict

from demo.library_transfer.reader.engine import tokens

LIMIT = 220
HANDLE = re.compile(r"\[((?:S\d+)(?:\s*[,;]\s*S\d+)*)\]", re.I)


def ordered(rows):
    return sorted(rows, key=lambda s: (s["document"], s["start_line"], s["start_char"]))


def coordinate(s):
    return s["document"], s["start_line"], s["start_char"], s["end_char"]


def contiguous(left, right, lines):
    if left["document"] != right["document"]:
        return False
    doc = lines[left["document"]]
    lo, hi = left["end_line"], right["start_line"]
    if lo == hi:
        return (
            left["end_char"] <= right["start_char"] and not doc[lo - 1][left["end_char"] : right["start_char"]].strip()
        )
    return (
        lo < hi
        and not doc[lo - 1][left["end_char"] :].strip()
        and not doc[hi - 1][: right["start_char"]].strip()
        and all(not v.strip() for v in doc[lo : hi - 1])
    )


def runs(rows, lines):
    result = []
    for s in ordered(rows):
        if result and contiguous(result[-1][-1], s, lines):
            result[-1].append(s)
        else:
            result.append([s])
    return result


def body(group, lines):
    parts = []
    for run in runs(group, lines):
        first, last = run[0], run[-1]
        original = lines[first["document"]]
        lo, hi = first["start_line"], last["end_line"]
        if lo == hi:
            parts.append(original[lo - 1][first["start_char"] : last["end_char"]])
        else:
            parts.append(
                "\n".join(
                    [
                        original[lo - 1][first["start_char"] :],
                        *original[lo : hi - 1],
                        original[hi - 1][: last["end_char"]],
                    ]
                )
            )
    return "\n[…]\n".join(parts)


class Bindings:
    def __init__(self, catalogue):
        cards = defaultdict(list)
        for entry in catalogue:
            cards[entry["document"], entry["card"]].append((entry["start_line"], entry["end_line"]))
        self.by_doc = defaultdict(list)
        for (doc, _), spans in cards.items():
            if len(spans) > 1:
                self.by_doc[doc].append(sorted(spans))

    def complete_groups(self, sources, lines):
        by_doc = defaultdict(lambda: defaultdict(list))
        for s in sources:
            by_doc[s["document"]][s["start_line"]].append(s)
        found = []
        for doc, line_map in by_doc.items():
            complete = set()
            for n, members in line_map.items():
                pieces = runs(members, lines)
                if len(pieces) == 1 and body(members, lines).strip() == lines[doc][n - 1].strip():
                    complete.add(n)
            for spans in self.by_doc[doc]:
                required = {n for lo, hi in spans for n in range(lo, hi + 1) if lines[doc][n - 1].strip()}
                if required and required <= complete:
                    rows = [s for n in sorted(required) for s in line_map[n]]
                    count = len(runs(rows, lines))
                    size = tokens(body(rows, lines))
                    if 2 <= count <= 3 and size <= LIMIT:
                        found.append((size, rows))
        found.sort(key=lambda pair: pair[0])
        return [rows for _, rows in found]


def display(packet, lines, bindings=None, cap=900):
    sources = packet["sources"]
    for s in sources:
        lo, hi = s["start_char"], s["end_char"]
        line = s["start_line"]
        if (
            line != s["end_line"]
            or lines[s["document"]][line - 1][lo:hi] != s["text"]
            or s["text"] not in packet["text"]
        ):
            raise ValueError("Unverified or invisible original source")
    rank = {coordinate(s): i for i, s in enumerate(sources)}
    if len(rank) != len(sources):
        raise ValueError("Duplicate original coordinate")
    groups = []
    consumed = set()
    if bindings is not None:
        for group in bindings.complete_groups(sources, lines):
            keys = {coordinate(s) for s in group}
            if not keys & consumed:
                groups.append(group)
                consumed.update(keys)
    remaining = [s for s in sources if coordinate(s) not in consumed]
    for run in runs(remaining, lines):
        group = []
        for s in run:
            if group and tokens(body([*group, s], lines)) > LIMIT:
                groups.append(group)
                group = []
            group.append(s)
        groups.append(group)
    groups.sort(key=lambda g: min(rank[coordinate(s)] for s in g))
    by_doc = defaultdict(list)
    for g in groups:
        by_doc[g[0]["document"]].append(g)
    text = []
    targets = {}
    disjoint = 0
    for doc, matches in by_doc.items():
        cards = []
        for g in matches:
            handle = f"S{len(targets) + 1}"
            targets[handle] = [list(coordinate(s)) for s in ordered(g)]
            disjoint += int(len(runs(g, lines)) > 1)
            cards.append(f"[{handle}] {body(g, lines)}")
        text.append(doc + "\n" + "\n".join(cards))
    view = "\n\n".join(text)
    flattened = [tuple(x) for coords in targets.values() for x in coords]
    assert len(flattened) == len(rank) and set(flattened) == set(rank)
    collision = any(HANDLE.search(s["text"]) for s in sources)
    if collision or tokens(view) > cap or not all(s["text"] in view for s in sources):
        return packet, {"targets": {}, "disjointGroups": 0, "fallback": True}
    return {**packet, "text": view, "tokens": tokens(view)}, {
        "targets": targets,
        "disjointGroups": disjoint,
        "fallback": False,
    }


def expand(answer, targets):
    def replace(match):
        labels = re.split(r"\s*[,;]\s*", match.group(1).upper())
        refs = []
        for label in labels:
            if label not in targets:
                refs.append("unrecognized citation " + label)
                continue
            refs.extend(f"{doc}:L{line} chars {start}-{end}" for doc, line, start, end in targets[label])
        return " ".join(f"[{ref}]" for ref in dict.fromkeys(refs))

    return HANDLE.sub(replace, answer)


def neutral(sources):
    return "\n".join(
        f"[{s['document']}:L{s['start_line']} chars {s['start_char']}-{s['end_char']}] {s['text']}"
        for s in ordered(sources)
    )
