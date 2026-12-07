"""Align search units to the original sentence or move every boundary while preserving the full size distribution."""

import bisect
import re
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

import numpy as np

from demo.library_transfer.reader.engine import DIVIDER, HEADING, Hybrid, tokens

ARMS = ("natural", "shifted", "withHeader", "raw85", "flat", "nearby", "wideNearby")
ENDING = re.compile(r"""[.!?]["'’”)}\]]*$""")
WORD = re.compile(r"\S+")


@dataclass(frozen=True)
class Unit:
    doc: int
    start: int
    end: int


class Body:
    def __init__(self, name, text):
        self.name = name
        self.text = text
        self.words = list(WORD.finditer(text))
        self.pos = [m.start() for m in self.words]
        self.mass = [0]
        for word in self.words:
            self.mass.append(self.mass[-1] + max(1, tokens(" " + word[0])))
        self.natural = []
        self.header = {}
        term = 0
        section = None
        table = None
        last_line = None
        for line in text.splitlines(keepends=True):
            begin = bisect.bisect_left(self.pos, term)
            term += len(line)
            end = bisect.bisect_left(self.pos, term)
            if begin == end:
                table = None
                last_line = None
                continue
            head = HEADING.match(line)
            is_row = line.count("|") >= 2
            if head:
                section = (begin, end) if end - begin <= 24 else None
            if DIVIDER.match(line):
                table = last_line if last_line and "|" in self.segment(*last_line) else None
            elif not is_row:
                table = None
            dependency = table if is_row and table and not DIVIDER.match(line) else section if not head else None
            if not head and last_line and self.segment(*last_line).rstrip().endswith(":") and end - begin <= 70:
                dependency = last_line if last_line[1] - last_line[0] <= 24 else dependency
            a = begin
            for i in range(begin + 1, end + 1):
                boundary = i == end or self.mass[i] - self.mass[a] >= 96
                if not is_row and i < end and ENDING.search(self.words[i - 1][0]) and self.words[i][0][:1].isupper():
                    boundary = True
                if boundary:
                    self.natural.append((a, i))
                    if dependency and dependency != (a, i):
                        self.header[(a, i)] = dependency
                    a = i
            last_line = (begin, end)
        assert sum(b - a for a, b in self.natural) == len(self.words)

    def segment(self, a, b):
        return self.text[self.words[a].start() : self.words[b - 1].end()]

    def char_range(self, a, b):
        return [self.words[a].start(), self.words[b - 1].end()]

    def artificial(self):
        lengths = [b - a for a, b in self.natural]
        cut = len(lengths) // 2
        start = 0
        out = []
        for length in lengths[cut:] + lengths[:cut]:
            out.append((start, start + length))
            start += length
        assert start == len(self.words)
        return out

    def fixed(self, size):
        out = []
        start = 0
        while start < len(self.words):
            end = max(start + 1, bisect.bisect_right(self.mass, self.mass[start] + size) - 1)
            out.append((start, end))
            if end == len(self.words):
                break
            start = max(start + 1, bisect.bisect_left(self.mass, self.mass[end] - size // 5))
        return out


class Search:
    def __init__(self, documents, encoder):
        self.bodies = [Body(name, text) for name, text in documents.items()]
        self.units = {}
        self.indices = {}
        self.seconds = {}
        for method in ("natural", "shifted", "withHeader", "raw85", "flat", "wide"):
            start = perf_counter()
            units = []
            texts = []
            for d, body in enumerate(self.bodies):
                cases = (
                    body.natural
                    if method in ("natural", "withHeader")
                    else body.artificial()
                    if method == "shifted"
                    else body.fixed({"raw85": 85, "flat": 190, "wide": 425}[method])
                )
                for a, b in cases:
                    units.append(Unit(d, a, b))
                    text = body.segment(a, b)
                    if method == "withHeader" and (a, b) in body.header:
                        text = body.segment(*body.header[a, b]) + "\n" + text
                    texts.append(body.name + "\n" + text)
            self.units[method] = units
            self.indices[method] = Hybrid(texts, encoder)
            self.seconds[method] = perf_counter() - start

    def close(self):
        for ix in self.indices.values():
            ix.db.close()

    def packet(self, arm, order, scores, cap):
        method = {"nearby": "flat", "wideNearby": "wide"}.get(arm, arm)
        units = self.units[method]
        cards = []
        chosen = defaultdict(list)
        ranges = []
        used = 0
        for index in order:
            entry = units[index]
            group = [entry]
            body = self.bodies[entry.doc]
            if arm == "withHeader" and (entry.start, entry.end) in body.header:
                group.insert(0, Unit(entry.doc, *body.header[entry.start, entry.end]))
            if arm in ("nearby", "wideNearby"):
                neighbours = [k for k in (index - 1, index + 1) if 0 <= k < len(units) and units[k].doc == entry.doc]
                if neighbours:
                    group.append(units[max(neighbours, key=lambda k: scores[k])])
            for unit in group:
                body = self.bodies[unit.doc]
                pos = unit.start
                gaps = []
                for a, b in sorted(chosen[unit.doc]):
                    if pos >= unit.end:
                        break
                    if b <= pos:
                        continue
                    if a >= unit.end:
                        break
                    if a > pos:
                        gaps.append((pos, min(a, unit.end)))
                    pos = max(pos, b)
                if pos < unit.end:
                    gaps.append((pos, unit.end))
                for a, b in gaps:

                    def card(end, doc_number=unit.doc + 1, start=a, current=body):
                        return f"[d{doc_number}:{start + 1}-{end}] " + current.segment(start, end)

                    def cost(end):
                        return tokens("\n".join([*cards, card(end)]))

                    if cost(b) > cap:
                        low, high = a, b
                        while low < high:
                            m = (low + high + 1) // 2
                            if cost(m) <= cap:
                                low = m
                            else:
                                high = m - 1
                        b = low
                    if b <= a:
                        continue
                    cards.append(card(b))
                    chosen[unit.doc].append((a, b))
                    ranges.append([unit.doc, *body.char_range(a, b)])
                    used = tokens("\n".join(cards))
            if cap - used < 10:
                break
        assert used <= cap
        return dict(tokens=used, ranges=ranges)

    def query(self, q, vec):
        scores = {name: idx.scores(q, vec) for name, idx in self.indices.items()}
        ranks = {name: np.argsort(-val, kind="stable") for name, val in scores.items()}
        out = {}
        for arm in ARMS:
            name = {"nearby": "flat", "wideNearby": "wide"}.get(arm, arm)
            for cap in (160, 450, 900):
                out[f"{arm}/{cap}"] = self.packet(arm, ranks[name], scores[name], cap)
        return out
