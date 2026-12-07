"""Propose original ranges from a sustained, same-format series of printed ordinal line starts."""

import bisect
import re
from collections import defaultdict

from demo.library_transfer.paper_tree.nodes import Node

LEAD = re.compile(
    r"^[ \t]*(?:(?P<label>article|section|chapter|part)[ \t]+)?(?P<open>\()?"
    r"(?P<raw>[1-9][0-9]?|[IVXL]+)(?P<suffix>[.)\-:]?)(?=[ \t]|$)",
    re.I,
)
ROMAN = [
    "I",
    "II",
    "III",
    "IV",
    "V",
    "VI",
    "VII",
    "VIII",
    "IX",
    "X",
    "XI",
    "XII",
    "XIII",
    "XIV",
    "XV",
    "XVI",
    "XVII",
    "XVIII",
    "XIX",
    "XX",
    "XXI",
    "XXII",
    "XXIII",
    "XXIV",
    "XXV",
    "XXVI",
    "XXVII",
    "XXVIII",
    "XXIX",
    "XXX",
]


def printed(line):
    m = LEAD.match(line)
    if not m or (m["open"] and m["suffix"] != ")") or (not m["suffix"] and not m["label"]):
        return None
    raw = m["raw"]
    if raw.isdecimal():
        fmt, ordinal = "arabic", int(raw)
    elif raw.upper() in ROMAN:
        fmt, ordinal = "roman", ROMAN.index(raw.upper()) + 1
    else:
        return None
    style = ((m["label"] or "").lower(), fmt, m["open"] or "", m["suffix"])
    return style, ordinal


def detect(source):
    series = defaultdict(list)
    starts = []
    off = 0
    for line in source.splitlines(keepends=True):
        starts.append(off)
        item = printed(line.rstrip("\r\n"))
        if item:
            style, number = item
            series[style].append((number, off))
        off += len(line)
    found = []
    for style, events in series.items():
        active = []
        for n, pos in events:
            if active and n != len(active) + 1:
                if len(active) >= 4:
                    found.append((style, active))
                active = []
            if n == len(active) + 1:
                active.append(pos)
        if len(active) >= 4:
            found.append((style, active))
    eligible = [(k, x) for k, x in found if x[0] <= len(source) / 4 and x[-1] >= len(source) / 2]
    if not eligible:
        return [], [], []
    _, marks = max(eligible, key=lambda z: (len(z[1]), z[1][-1] - z[1][0], -z[1][0]))
    pos = sorted({0, *marks, len(source)})
    nodes = [Node(a, b) for a, b in zip(pos, pos[1:], strict=False)]
    sizes = [n.hi - n.lo for n in reversed(nodes)]
    target = [0]
    for size in sizes:
        target.append(target[-1] + size)
    shifted = [Node(a, b) for a, b in zip(target, target[1:], strict=False)]
    boundaries = [0]
    inner = target[1:-1]
    eligible_starts = sorted({0, *starts, len(source)})
    for i, offset in enumerate(inner):
        first = bisect.bisect_right(eligible_starts, boundaries[-1])
        last = len(eligible_starts) - 2 - (len(inner) - i - 1)
        near = bisect.bisect_left(eligible_starts, offset, first, last + 1)
        candidates = {min(last, max(first, near)), min(last, max(first, near - 1))}
        boundaries.append(min((eligible_starts[k] for k in candidates), key=lambda a: (abs(a - offset), a)))
    boundaries.append(len(source))
    aligned = [Node(a, b) for a, b in zip(boundaries, boundaries[1:], strict=False)]
    assert all(x.lo < x.hi for x in nodes + shifted + aligned)
    assert sorted(n.hi - n.lo for n in nodes) == sorted(n.hi - n.lo for n in shifted)
    return nodes, shifted, aligned
