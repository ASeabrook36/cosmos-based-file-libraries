"""Search full fixed windows, whole sections, or fine children with addressable authored ancestors."""

import bisect
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

import numpy as np

from demo.library_transfer.reader.engine import HEADING, TOK, Hybrid, tokens

ARMS = (
    "fixed500",
    "near500",
    "direct5000",
    "wholeSection",
    "fixedParent",
    "neutralParent",
    "authoredParent",
    "near190",
)
CAPS = (900, 5500)


@dataclass(frozen=True, order=True)
class Span:
    doc: str
    lo: int
    hi: int


class Source:
    def __init__(self, name, text):
        self.name, self.text = name, text
        self.starts = []
        heads = []
        pos = 0
        for line in text.splitlines(keepends=True):
            self.starts.append(pos)
            if match := HEADING.match(line):
                heads.append((pos, len(match[1])))
            pos += len(line)
        self.lines = text.splitlines()
        self.root = Span(name, 0, len(text))
        self.stack = {}
        self.parents = {}
        self.sections = []
        self.children = []
        stops = [p for p, _ in heads] + [len(text)]
        if heads and heads[0][0] > 0 or not heads:
            self.sections.append(Span(name, 0, stops[0]))
            self.parents[self.sections[-1]] = [self.root]
        open_heads = []
        for i, (start, depth) in enumerate(heads):
            while open_heads and open_heads[-1][0] >= depth:
                open_heads.pop()
            end = next((p for p, d in heads[i + 1 :] if d <= depth), len(text))
            branch = Span(name, start, end)
            open_heads.append((depth, branch))
            section = Span(name, start, stops[i + 1])
            self.sections.append(section)
            self.parents[section] = list(dict.fromkeys([v for _, v in reversed(open_heads)] + [self.root]))
        self.at = self.token_offsets(text)
        for section in self.sections:
            for child in self.windows(section, 500):
                self.children.append(child)
                self.stack[child] = list(dict.fromkeys([section, *self.parents[section]]))

    @staticmethod
    def token_offsets(text):
        # Byte-token boundaries can split a Unicode character. Round them to its start.
        ids = TOK.encode_ordinary(text)
        decoded, starts = TOK.decode_with_offsets(ids) if ids else ("", [])
        assert decoded == text
        return starts + [len(text)]

    def windows(self, span, size):
        if span.lo >= span.hi:
            return []
        first = bisect.bisect_left(self.at, span.lo)
        last = bisect.bisect_left(self.at, span.hi)
        result = []
        i = first
        while i < last or not result:
            j = min(last, i + size)
            lo = span.lo if not result else self.at[i]
            hi = span.hi if j == last else self.at[j]
            if hi > lo:
                result.append(Span(span.doc, lo, hi))
            if j >= last:
                break
            i = j - size // 10
        return result

    def grid(self, child, parent):
        a, b, c, d = [bisect.bisect_left(self.at, pos) for pos in (parent.lo, parent.hi, child.lo, child.hi)]
        length = max(b - a, d - c)
        if not length:
            return child
        lo = max(0, min(c, max(d - length, (c + d) // (2 * length) * length), len(self.at) - 1 - length))
        return Span(self.name, min(self.at[lo], child.lo), max(self.at[min(len(self.at) - 1, lo + length)], child.hi))

    def card(self, span):
        first = bisect.bisect_right(self.starts, span.lo)
        last = bisect.bisect_right(self.starts, span.hi - 1)
        return f"[{self.name}:L{first}-L{last}]\n" + self.text[span.lo : span.hi]


def gaps(span, seen):
    start = span.lo
    for lo, hi in sorted(seen):
        if hi <= start:
            continue
        if lo >= span.hi:
            break
        if start < lo:
            yield Span(span.doc, start, lo)
        start = max(start, hi)
    if start < span.hi:
        yield Span(span.doc, start, span.hi)


def contains(outer, inner):
    return outer.doc == inner.doc and outer.lo <= inner.lo and inner.hi <= outer.hi


class Library:
    def __init__(self, originals, encoder):
        self.docs = {k: Source(k, v) for k, v in sorted(originals.items()) if v.strip()}
        self.units, self.indexes, self.stats = {}, {}, {}
        for key in ("fixed500", "direct5000", "wholeSection", "child", "fine190"):
            start = perf_counter()
            spans = []
            for doc in self.docs.values():
                if key == "wholeSection":
                    spans.extend(doc.sections)
                elif key == "child":
                    spans.extend(doc.children)
                else:
                    spans.extend(doc.windows(doc.root, {"fixed500": 500, "direct5000": 5000, "fine190": 190}[key]))
            texts = [x.doc + "\n" + originals[x.doc][x.lo : x.hi] for x in spans]
            before = (encoder.inferred, encoder.warm_hits)
            index = Hybrid(texts, encoder)
            self.units[key], self.indexes[key] = spans, index
            self.stats[key] = dict(
                units=len(spans),
                vectorBytes=index.vectors.nbytes,
                textualIndexBytes=len(index.db.serialize()),
                indexTextBytes=sum(len(s.encode()) for s in texts),
                buildSeconds=perf_counter() - start,
                inferred=encoder.inferred - before[0],
                cached=encoder.warm_hits - before[1],
            )
        self.fixed_parents = {}
        for fine in self.units["fixed500"]:
            self.fixed_parents[fine] = next(big for big in self.units["direct5000"] if contains(big, fine))

    def close(self):
        for index in self.indexes.values():
            index.db.close()

    def query(self, question, vector):
        ranks, scores, timing = {}, {}, {}
        for k, ix in self.indexes.items():
            t = perf_counter()
            scores[k] = ix.scores(question, vector)
            ranks[k] = np.argsort(-scores[k], kind="stable").tolist()
            timing[k] = (perf_counter() - t) * 1000
        fine = defaultdict(list)
        for i in ranks["fixed500"]:
            s = self.units["fixed500"][i]
            fine[s.doc].append(s)
        return {(arm, cap): self.packet(arm, cap, ranks, scores, fine, timing) for arm in ARMS for cap in CAPS}

    def packet(self, arm, cap, ranks, scores, fine, timing):
        start = perf_counter()
        key = {
            "near500": "fixed500",
            "fixedParent": "fixed500",
            "authoredParent": "child",
            "neutralParent": "child",
            "near190": "fine190",
        }.get(arm, arm)
        spans, order = self.units[key], ranks[key]
        cards, choices, selected = [], [], []
        shown = defaultdict(list)
        used = 0
        helper_used = False
        for i in order:
            hit = spans[i]
            doc = self.docs[hit.doc]
            if not list(gaps(hit, shown[hit.doc])):
                continue
            group = [(hit, "passage")]
            if arm in ("near500", "near190"):
                adjacent = [j for j in (i - 1, i + 1) if 0 <= j < len(spans) and spans[j].doc == hit.doc]
                if adjacent:
                    group.append((spans[max(adjacent, key=lambda j: scores[key][j])], "neighbor"))
            elif arm in ("authoredParent", "neutralParent"):
                family = doc.stack[hit]
                others = [
                    spans[j] for j in order[:6] if spans[j].doc == hit.doc and doc.stack[spans[j]][0] != family[0]
                ]
                branches = [p for p in family[1:] if any(contains(p, other) for other in others)]
                for p, action in [(p, "chapter") for p in branches] + [(family[0], "section")]:
                    p = doc.grid(hit, p) if arm == "neutralParent" else p
                    if p != hit and tokens(doc.card(p)) + used + (2 if cards else 0) <= cap:
                        group = [(p, action)]
                        break
            elif arm == "fixedParent":
                p = self.fixed_parents[hit]
                if tokens(doc.card(p)) + used + (2 if cards else 0) <= cap:
                    group = [(p, "fixed-parent")]
            elif arm in ("direct5000", "wholeSection"):
                group = [(hit, "whole")]
            for candidate, action in group:
                for gap in gaps(candidate, list(shown[candidate.doc])):
                    body = self.docs[gap.doc]
                    prefix = "\n\n".join(cards) + ("\n\n" if cards else "")
                    actual = tokens(prefix + body.card(gap))
                    chosen = gap
                    if actual > cap:
                        if cap - used < 36:
                            continue
                        # All arms use the same query-located crop when a returned range cannot fit.
                        helper_used = True
                        anchor = next((s for s in fine[gap.doc] if min(s.hi, gap.hi) > max(s.lo, gap.lo)), gap)
                        center = (max(gap.lo, anchor.lo) + min(gap.hi, anchor.hi)) // 2
                        a, b = 0, gap.hi - gap.lo
                        while a < b:
                            width = (a + b + 1) // 2
                            pos = min(max(gap.lo, center - width // 2), gap.hi - width)
                            if tokens(prefix + body.card(Span(gap.doc, pos, pos + width))) <= cap:
                                a = width
                            else:
                                b = width - 1
                        if not a:
                            continue
                        pos = min(max(gap.lo, center - a // 2), gap.hi - a)
                        chosen = Span(gap.doc, pos, pos + a)
                        action = "anchored-crop"
                    cards.append(body.card(chosen))
                    selected.append(chosen)
                    choices.append(action)
                    shown[chosen.doc].append((chosen.lo, chosen.hi))
                    used = tokens("\n\n".join(cards))
                    assert used <= cap
            if cap - used < 36:
                break
        indices = {key, *(["fixed500"] if helper_used else [])}
        return dict(
            ranges=[[s.doc, s.lo, s.hi] for s in selected],
            choices=choices,
            tokens=used,
            queryMs=sum(timing[k] for k in indices) + 1000 * (perf_counter() - start),
        )
