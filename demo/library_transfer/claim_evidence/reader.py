"""Rank full-library passages and citable units using only the original page projection."""

import bisect
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.engine import Hybrid, terms, tokens


@dataclass(frozen=True)
class Span:
    doc: int
    start: int
    end: int


def gaps(part, seen):
    cursor = part.start
    for a, b in sorted(seen):
        if b <= cursor:
            continue
        if a >= part.end:
            break
        if a > cursor:
            yield Span(part.doc, cursor, min(a, part.end))
        cursor = max(cursor, b)
    if cursor < part.end:
        yield Span(part.doc, cursor, part.end)


class Packet:
    def __init__(self, pages):
        self.pages = pages
        self.blocks = []
        self.parts = []
        self.seen = defaultdict(list)
        self.used = 0

    def render(self, ranges):
        p = self.pages[ranges[0].doc]
        content = "\n".join(p["text"][r.start : r.end] for r in ranges)
        return f"[S{len(self.parts) + 1}] {p['title']}\n{content}"

    def add(self, spans, cap, *, trim=False):
        if self.used >= cap or not spans:
            return False
        ranges = [g for r in spans for g in gaps(r, self.seen[r.doc])]
        if not ranges:
            return False
        assert len({r.doc for r in ranges}) == 1
        part = self.render(ranges)
        previous = "\n\n".join(self.parts)
        prefix = previous + "\n\n" if previous else ""
        count = tokens(prefix + part)
        if count > cap:
            if not trim:
                return False
            kept = []
            for r in ranges:
                if tokens(prefix + self.render([*kept, r])) <= cap:
                    kept.append(r)
                    continue
                lo, hi = r.start, r.end
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    maybe = [*kept, Span(r.doc, r.start, mid)]
                    if tokens(prefix + self.render(maybe)) <= cap:
                        lo = mid
                    else:
                        hi = mid - 1
                if lo > r.start:
                    kept.append(Span(r.doc, r.start, lo))
                break
            if not kept:
                return False
            ranges = kept
            part = self.render(ranges)
            count = tokens(prefix + part)
        for r in ranges:
            self.seen[r.doc].append((r.start, r.end))
        self.parts.append(part)
        self.blocks.append([(r.doc, r.start, r.end) for r in ranges])
        self.used = count
        return True


class BatchEncoder:
    def __init__(self, encoder):
        self.encoder = encoder

    def encode(self, texts):
        array = []
        for i in range(0, len(texts), 384):
            array.append(self.encoder.encode(texts[i : i + 384]))
        return np.concatenate(array)


class Index:
    def __init__(self, pages, encoder):
        self.pages = pages
        self.offsets = []
        self.lookup = []
        self.windows = {190: [], 425: []}
        self.groups = {190: {}, 425: {}}
        self.flat = {}
        self.fts = {}
        self.units = []
        self.units_by_doc = defaultdict(list)
        self.storage = {}
        for doc, page in enumerate(pages):
            src = Source(page["text"])
            self.offsets.append(src.chars)
            starts = sorted((v["start"], v["end"], k) for k, v in page["elements"].items() if v["start"] < v["end"])
            self.lookup.append(([x[0] for x in starts], starts))
            for width, windows in self.windows.items():
                start = len(windows)
                windows.extend(Span(doc, n.lo, n.hi) for n in src.windows(width, width // 10))
                for i in range(start, len(windows)):
                    self.groups[width][i] = (max(start, i - 1), min(len(windows) - 1, i + 1))
            for u in page["units"]:
                body = [k for k in u["body"] if self.value(doc, k).strip()]
                if body:
                    assert len(body) == 1
                    self.units_by_doc[doc].append(len(self.units))
                    self.units.append(
                        (doc, body[0], tuple(k for k in u["context"] if k != "title" and self.value(doc, k).strip()))
                    )
        for width, wins in self.windows.items():
            self.flat[width] = Hybrid(
                [pages[s.doc]["title"] + "\n" + self.value_span(s) for s in wins], BatchEncoder(encoder)
            )
            ix = self.flat[width]
            self.storage[f"flat{width}"] = dict(
                count=len(wins), denseBytes=ix.vectors.nbytes, lexicalBytes=len(ix.db.serialize())
            )
            print("Built passage index", width, len(wins), flush=True)
        for kind in ("bodyOnly", "governing"):
            db = sqlite3.connect(":memory:")
            db.execute("CREATE VIRTUAL TABLE item USING fts5(body,path,title,content='',tokenize='porter unicode61')")

            def entries(variant):
                for i, (d, body, path) in enumerate(self.units, 1):
                    context = "\n".join(self.value(d, k) for k in path) if variant == "governing" else ""
                    yield i, self.value(d, body), context, pages[d]["title"]

            db.executemany("INSERT INTO item(rowid,body,path,title) VALUES (?,?,?,?)", entries(kind))
            db.commit()
            self.fts[kind] = db
            self.storage[kind] = dict(count=len(self.units), lexicalBytes=len(db.serialize()), extraVectors=0)

    def close(self):
        for ix in self.flat.values():
            ix.db.close()
        for db in self.fts.values():
            db.close()

    def value_span(self, s):
        return self.pages[s.doc]["text"][s.start : s.end]

    def span(self, d, k):
        element = self.pages[d]["elements"][k]
        return Span(d, element["start"], element["end"])

    def value(self, d, k):
        return self.value_span(self.span(d, k))

    def lexical(self, query, kind, original):
        words = terms(query)[:64]
        if not words:
            return []
        expr = " OR ".join('"' + w + '"' for w in words)
        selected = self.fts[kind].execute(
            "SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item,2.0,1.25,1.0),rowid LIMIT 256", (expr,)
        )
        candidates, anchors = [], defaultdict(list)
        for rank, i in enumerate(original[:24]):
            s = self.windows[190][i]
            anchors[s.doc].append((rank, s))
        for rank, (idx,) in enumerate(selected):
            d, k, _ = self.units[idx - 1]
            if d not in anchors:
                continue
            s = self.span(d, k)
            score = 1 / (12 + rank) + 0.65 / (12 + anchors[d][0][0])
            overlap = next((r for r, v in anchors[d] if max(s.start, v.start) < min(s.end, v.end)), None)
            if overlap is not None:
                score += 0.35 / (12 + overlap)
            candidates.append((-score, idx - 1))
        return [i for _, i in sorted(candidates)]

    def near(self, width, order, scores):
        out = []
        for j in order[:256]:
            out.append(j)
            a, b = self.groups[width][j]
            neighbors = [n for n in (a, b) if n != j]
            if neighbors:
                out.append(max(neighbors, key=lambda n: scores[n]))
        return list(dict.fromkeys(out))

    def fill(self, packet, width, order, cap):
        for j in order[:128]:
            if packet.used >= cap - 7:
                break
            packet.add([self.windows[width][j]], cap, trim=True)

    def neighborhood(self, d, body, cap):
        """Choose a symmetric physical neighborhood with the same single-block allowance."""
        s = self.span(d, body)
        at = self.offsets[d]
        left, right = bisect.bisect_left(at, s.start), bisect.bisect_left(at, s.end)
        lo, hi = 0, cap + 2
        best = s
        while lo < hi:
            n = (lo + hi + 1) // 2
            a, b = max(0, left - n // 2), min(len(at) - 1, right + (n + 1) // 2)
            tentative = Span(d, min(at[a], s.start), max(at[b], s.end))
            if tokens(self.value_span(tentative)) <= cap:
                best = tentative
                lo = n
            else:
                hi = n - 1
        return [best]

    def structured(self, kind, order, candidates, cap, *, physical=False):
        chosen = Packet(self.pages)
        for i in candidates:
            if len(chosen.parts) == 3:
                break
            d, k, ctx = self.units[i]
            body = self.span(d, k)
            if not list(gaps(body, chosen.seen[d])):
                continue
            ids = (*ctx, k) if kind == "governing" else (k,)
            chosen.add([self.span(d, x) for x in ids], cap // 2)
        if physical:
            near = Packet(self.pages)
            for block in chosen.blocks:
                d, start, end = block[-1]
                # The final range is the body, which can be partly seen in an earlier context.
                elem_starts, elements = self.lookup[d]
                idx = bisect.bisect_right(elem_starts, start) - 1
                assert idx >= 0 and elements[idx][0] <= start < end <= elements[idx][1]
                allowance = tokens("\n".join(self.pages[d]["text"][a:b] for _, a, b in block))
                near.add(self.neighborhood(d, elements[idx][2], allowance), cap // 2)
            chosen = near
        self.fill(chosen, 190, order, cap)
        return chosen
