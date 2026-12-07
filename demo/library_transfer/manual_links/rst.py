"""Resolve Sphinx doc and ref roles against the source revision, without access to any questions."""

import bisect
import posixpath
import re
from collections import defaultdict
from dataclasses import dataclass

ROLE = re.compile(r":(doc|ref):`([^`]{1,512})`", re.I)
ANCHOR = re.compile(r"^\s*\.\.\s+_([^:\n]+):\s*$")
HEAD_CHARS = frozenset("=-~^\"*+#`'")


@dataclass(frozen=True)
class Edge:
    source: str
    start: int
    end: int
    begin_col: int
    end_col: int
    role: str
    target: str
    first: int
    last: int
    lead: tuple


def headings(lines):
    return [
        (n, lines[n - 1].strip())
        for n, line in enumerate(lines)
        if n
        and lines[n - 1].strip()
        and len(line.strip()) >= 3
        and len(set(line.strip())) == 1
        and line.strip()[0] in HEAD_CHARS
        and len(line.strip()) >= len(lines[n - 1].strip()) - 1
    ]


def substantive(text):
    x = text.strip()
    return bool(
        x
        and not x.startswith(("..", ":", "__", "=", "-", "*", "#", "|", ".."))
        and len(re.findall(r"[A-Za-z]{2,}", x)) >= 4
    )


class Manual:
    def __init__(self, root):
        self.lines = {p.relative_to(root).as_posix(): p.read_text().splitlines() for p in sorted(root.rglob("*.txt"))}
        self.heads = {d: headings(ls) for d, ls in self.lines.items()}
        labels = defaultdict(list)
        for doc, ls in self.lines.items():
            for n, s in enumerate(ls, 1):
                if m := ANCHOR.fullmatch(s):
                    labels[m[1].strip().casefold()].append((doc, n))
        self.edges = defaultdict(list)
        self.by_line = defaultdict(list)
        for doc, ls in self.lines.items():
            full = "\n".join(ls)
            starts = [0, *[m.end() for m in re.finditer("\n", full)]]
            for m in ROLE.finditer(full):
                role = m[1].lower()
                value = " ".join(m[2].split())
                explicit = re.search(r"<([^<>]+)>\s*$", value)
                dest = (explicit[1] if explicit else value).strip()
                if role == "doc":
                    path = dest.lstrip("/") if dest.startswith("/") else posixpath.join(posixpath.dirname(doc), dest)
                    target = posixpath.normpath(path).removesuffix(".txt") + ".txt"
                    if target not in self.lines:
                        continue
                    first, last = 1, len(self.lines[target])
                else:
                    matches = labels.get(dest.casefold(), [])
                    if len(matches) != 1:
                        continue
                    target, first = matches[0]
                    hh = [n for n, _ in self.heads[target] if n >= first]
                    # A label immediately before a heading includes that heading and its body.
                    body = next((n for n in hh if n - first <= 5), None)
                    last = next((n - 1 for n in hh if n > (body or first)), len(self.lines[target]))
                if target == doc:
                    continue
                head_lines = {n for n, _ in self.heads[target]}
                lead = tuple(
                    n for n in range(first, last + 1) if n not in head_lines and substantive(self.lines[target][n - 1])
                )[:3]
                if not lead:
                    continue
                a, b = bisect.bisect_right(starts, m.start()), bisect.bisect_right(starts, m.end() - 1)
                edge = Edge(
                    doc, a, b, m.start() - starts[a - 1], m.end() - starts[b - 1], role, target, first, last, lead
                )
                self.edges[doc].append(edge)
                for n in range(a, b + 1):
                    self.by_line[doc, n].append(edge)
