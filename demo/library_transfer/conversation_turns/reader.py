"""Use recorded speaker identities to select attributable excerpts of original dialogue."""

import gzip
import json
import re
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from time import perf_counter

import numpy as np

from demo.library_transfer.claim_evidence.reader import BatchEncoder, Packet, Span
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.engine import Hybrid, terms

from .sources import SPEECH, normalized

ROLES = {
    "mr",
    "ms",
    "mrs",
    "dr",
    "chief",
    "justice",
    "judge",
    "host",
    "professor",
    "hon",
    "and",
    "the",
    "court",
    "clerk",
    "speaker",
    "sir",
    "officer",
    "speakerphone",
}


def aliases(raw):
    # Shared accounts and joint attributions can be searched by their full recorded name.
    first = re.split(r"[,;(]", raw, maxsplit=1)[0].strip()
    parts = normalized(first).split()
    if not parts:
        return "", set()
    combined = bool(re.search(r"\s(?:&|and)\s|/|@", raw, re.I))
    clean = [w for w in parts if w not in ROLES]
    identity = normalized(raw) if combined or not clean else " ".join(clean)
    forms = {identity}
    if not combined and clean:
        forms.update({clean[0], clean[-1]})
    return identity, {f for f in forms if len(f) >= 3 and f not in ROLES}


class Turns:
    def __init__(self, pages, ordinary):
        self.pieces = []
        self.names = defaultdict(set)
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE t USING fts5(body, tokenize='porter unicode61')")
        for d, p in enumerate(pages):
            positions = [s.start for s in ordinary[d]]
            identities = []
            for turn in p["turns"]:
                person, forms = aliases(turn["name"])
                identities.append(person)
                for form in forms:
                    self.names[form].add(person)
            for i, t in enumerate(p["turns"]):
                src = Source(p["text"][t["body"] : t["hi"]])
                for window in src.windows(88, 8):
                    a, b = t["body"] + window.lo, t["body"] + window.hi
                    parent = max(0, bisect_right(positions, (a + b) // 2) - 1)
                    self.pieces.append(
                        (
                            d,
                            t["lo"],
                            t["body"],
                            a,
                            b,
                            ordinary[d][parent],
                            identities[i],
                            identities[(i + 1) % len(identities)],
                        )
                    )
        self.longest = max((len(x.split()) for x in self.names), default=1)
        self.db.executemany(
            "INSERT INTO t(rowid,body) VALUES (?,?)",
            ((i, pages[d]["text"][a:b]) for i, (d, _, _, a, b, *_) in enumerate(self.pieces, 1)),
        )

    def resolve(self, question):
        if not SPEECH.search(question):
            return None, set()
        words = normalized(question).split()
        names, matched = set(), set()
        i = 0
        while i < len(words):
            for end in range(min(i + self.longest, len(words)), i, -1):
                found = self.names.get(" ".join(words[i:end]))
                if found:
                    names.update(found)
                    matched.update(words[i:end])
                    i = end
                    break
            else:
                i += 1
        return (next(iter(names)), matched) if len(names) == 1 else (None, set())

    def search(self, question, name, matched, ranks):
        residual = [w for w in terms(question) if w not in matched and not SPEECH.fullmatch(w)]
        words = residual or terms(question)
        lex = {}
        if words:
            expr = " OR ".join('"' + w + '"' for w in words[:64])
            lex = {
                idx - 1: i
                for i, (idx,) in enumerate(
                    self.db.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t),rowid", (expr,))
                )
            }

        # Use the existing first-stage dense scores, with no second embedding at intake or query time.
        def score(i):
            return 1 / (12 + ranks[self.pieces[i][5]]) + (1 / (12 + lex[i]) if i in lex else 0)

        order = sorted(range(len(self.pieces)), key=lambda i: (-score(i), i))

        def first(which):
            result = []
            seen = set()
            for i in order:
                d, h, body, a, b, _, real, moved = self.pieces[i]
                if which == "speaker" and real != name or which == "displaced" and moved != name:
                    continue
                if (d, h) in seen:
                    continue
                seen.add((d, h))
                ranges = [Span(d, h, b)] if a == body else [Span(d, h, body), Span(d, a, b)]
                result.append(ranges)
                if len(result) == 3:
                    break
            return result

        return {arm: first(arm) for arm in ("speaker", "roleBlind", "displaced")}


class Library:
    def __init__(self, pages, encoder):
        self.pages = pages
        self.sources = [Source(p["text"]) for p in pages]
        self.windows, self.neighbors, self.index = {}, {}, {}
        self.startup = {}
        ordinary = defaultdict(list)
        for width in (190, 425):
            t0 = perf_counter()
            spans, nearby = [], []
            for d, source in enumerate(self.sources):
                group = [Span(d, n.lo, n.hi) for n in source.windows(width, width // 10)]
                start = len(spans)
                spans.extend(group)
                nearby.extend(
                    [[j for j in (i - 1, i + 1) if start <= j < len(spans)] for i in range(start, len(spans))]
                )
                if width == 190:
                    ordinary[d] = group
            self.windows[width], self.neighbors[width] = spans, nearby
            self.index[width] = Hybrid([pages[s.doc]["text"][s.start : s.end] for s in spans], BatchEncoder(encoder))
            self.startup[str(width)] = (perf_counter() - t0) * 1000
        t0 = perf_counter()
        self.turns = Turns(pages, ordinary)
        self.startup["relations"] = (perf_counter() - t0) * 1000
        self.storage = {
            "speakerFTSBytes": len(self.turns.db.serialize()),
            "relationRows": len(self.turns.pieces),
            "gzipRelationBytes": len(
                gzip.compress(
                    json.dumps(
                        [(d, h, t, a, b, sp.start, sp.end, name) for d, h, t, a, b, sp, name, _ in self.turns.pieces],
                        separators=(",", ":"),
                    ).encode(),
                    mtime=0,
                )
            ),
            "ordinaryWindows190": len(self.windows[190]),
        }

    def close(self):
        self.turns.db.close()
        for ix in self.index.values():
            ix.db.close()

    def fill(self, packet, spans, cap):
        for span in spans:
            if cap - packet.used < 9:
                break
            packet.add([span], cap, trim=True)
        return packet

    def prepare(self, question, vector):
        ranked, times = {}, {}
        for width in (190, 425):
            t = perf_counter()
            scores = self.index[width].scores(question, vector)
            order = np.argsort(-scores, kind="stable").tolist()
            label = "flat" + str(width)
            ranked[label] = [self.windows[width][i] for i in order]
            seen = set()
            near = []
            for i in order:
                for j in [i, *sorted(self.neighbors[width][i], key=lambda j: (-scores[j], j))[:1]]:
                    if j not in seen:
                        seen.add(j)
                        near.append(self.windows[width][j])
            ranked["near" + str(width)] = near
            times[width] = (perf_counter() - t) * 1000
        t = perf_counter()
        name, matched = self.turns.resolve(question)
        ranks = {s: i for i, s in enumerate(ranked["flat190"])}
        supplement = self.turns.search(question, name, matched, ranks) if name else {}
        times["relation"] = (perf_counter() - t) * 1000
        return ranked, supplement, times

    def packets(self, ranking, supplements, times, cap):
        output = {}

        def save(arm, packet, ms):
            output[arm] = dict(blocks=packet.blocks, tokens=packet.used, ms=ms)

        for arm, width in (("flat190", 190), ("near190", 190), ("near425", 425)):
            t = perf_counter()
            p = self.fill(Packet(self.pages), ranking[arm], cap)
            save(arm, p, times[width] + (perf_counter() - t) * 1000)
        first = ranking["flat190"][0]
        source = self.sources[first.doc]
        for arm in ("wholeIfFits", "parent5000"):
            t = perf_counter()
            p = Packet(self.pages)
            if arm == "wholeIfFits":
                ok = p.add([Span(first.doc, 0, len(source.text))], cap)
                if not ok:
                    output[arm] = {**output["flat190"], "ms": output["flat190"]["ms"] + (perf_counter() - t) * 1000}
                    continue
            else:
                midpoint = (first.start + first.end) // 2
                at = max(0, bisect_right(source.chars, midpoint) - 1)
                size = min(cap - 12, 5000, len(source.chars) - 1)
                start = max(0, min(len(source.chars) - 1 - size, at - size // 2))
                p.add([Span(first.doc, source.chars[start], source.chars[start + size])], cap, trim=True)
            self.fill(p, ranking["flat190"], cap)
            save(arm, p, times[190] + (perf_counter() - t) * 1000)
        for arm in ("speaker", "roleBlind", "displaced"):
            if not supplements.get(arm):
                output[arm] = {**output["flat190"], "ms": output["flat190"]["ms"] + times["relation"]}
                continue
            t = perf_counter()
            p = Packet(self.pages)
            extra = min(300, max(96, int(0.4 * cap)))
            for spans in supplements[arm]:
                p.add(spans, extra, trim=True)
            self.fill(p, ranking["flat190"], cap)
            save(arm, p, times[190] + times["relation"] + (perf_counter() - t) * 1000)
        return output
