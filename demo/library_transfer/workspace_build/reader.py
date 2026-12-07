"""Read frozen native-file workspaces using only the neutral question and authorized scope."""

import argparse
import gzip
import json
import sqlite3
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import ExitStack, closing
from itertools import zip_longest

import numpy as np

from demo.library_transfer.claim_evidence.reader import Packet, Span, gaps
from demo.library_transfer.mixed_operations.reader import load, sha, wire
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, terms

from .index import CACHE, OUT, PANELS, WIDTHS

BUDGETS = (900, 1900, 5000)
SEEDS = 128


def row_key(atom):
    loc = atom["location"]
    if "row" in loc and atom["kind"] in ("cell", "table_header"):
        return (loc["type"], loc.get("part"), loc.get("table"), loc.get("sheet"), loc["row"])
    return None


class Library:
    def __init__(self, directory, closers):
        self.docs = load(directory / "documents.json.gz")
        self.maps = []
        self.ends = []
        self.starts = []
        self.rows = []
        for d in self.docs:
            atoms = d["atoms"]
            self.maps.append({a["id"]: j for j, a in enumerate(atoms)})
            self.ends.append([a["end"] for a in atoms])
            self.starts.append([a["start"] for a in atoms])
            rows = defaultdict(list)
            for j, a in enumerate(atoms):
                key = row_key(a)
                if key is not None:
                    rows[key].append(j)
            self.rows.append(rows)
        self.flat = {}
        self.spans = {}
        self.first = {}
        for width in WIDTHS:
            ix = object.__new__(Hybrid)
            ix.db = closers.enter_context(
                closing(sqlite3.connect(f"file:{directory}/passages-{width}.sqlite?mode=ro", uri=True))
            )
            ix.vectors = np.load(directory / f"vectors-{width}.npy", mmap_mode="r")
            self.flat[width] = ix
            self.spans[width] = [Span(*map(int, r)) for r in np.load(directory / f"passages-{width}.npy")]
            assert len(ix.vectors) == len(self.spans[width])
            if width == 190:
                for s in self.spans[width]:
                    self.first.setdefault(s.doc, s)
        self.regions = np.load(directory / "regions.npy")
        self.fields = closers.enter_context(
            closing(sqlite3.connect(f"file:{directory}/regions.sqlite?mode=ro", uri=True))
        )

    def field_order(self, words):
        if not words:
            return []
        expr = " OR ".join('"' + w + '"' for w in words[:64])
        results = self.fields.execute(
            "SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item,1,2,1),rowid LIMIT ?", (expr, SEEDS)
        )
        return [tuple(map(int, self.regions[i - 1])) for (i,) in results]

    def original(self, d, j):
        a = self.docs[d]["atoms"][j]
        return self.docs[d]["text"][a["start"] : a["end"]]

    def pick(self, span, words):
        d = span.doc
        lo = bisect_right(self.ends[d], span.start)
        hi = bisect_left(self.starts[d], span.end)

        def overlap(j):
            a = self.docs[d]["atoms"][j]
            value = self.docs[d]["text"][max(a["start"], span.start) : min(a["end"], span.end)]
            return len(words.intersection(terms(value)))

        return max(range(lo, hi), key=overlap, default=None)

    def bundle(self, p, d, j, cap, events):
        atoms = self.docs[d]["atoms"]
        a = atoms[j]
        row = self.rows[d].get(row_key(a))
        if not (row or a["context"] or a.get("references")):
            return False
        if not any(gaps(Span(d, a["start"], a["end"]), p.seen[d])):
            return False
        groups = [row, [j]] if row and len(row) > 1 else [[j]]
        failures = 0
        for group in groups:
            ids = [self.maps[d][k] for i in group for k in atoms[i]["context"]]
            selectors = list(dict.fromkeys([*ids, *group]))
            ranges = [Span(d, atoms[i]["start"], atoms[i]["end"]) for i in selectors]
            if p.add(ranges, min(cap, p.used + 450)):
                events.append(
                    dict(
                        kind="row" if len(group) > 1 else a["kind"],
                        format=self.docs[d]["format"],
                        fallbackCell=bool(failures),
                        file=d,
                    )
                )
                refs = a.get("references", [])
                if len(refs) == 1:
                    opening = self.first.get(refs[0][0])
                    if opening and p.add([opening], cap):
                        events.append(dict(kind="explicit filename", file=d, target=opening.doc))
                return True
            failures += 1
        events.append(dict(kind="bundle unavailable at budget", file=d, format=self.docs[d]["format"]))
        return False

    def ordinary(self, p, width, rank, scores, cap, near):
        spans = self.spans[width]
        first = spans[rank]
        p.add([first], cap, trim=True)
        if near and p.used < cap - 7:
            neighbors = [k for k in (rank - 1, rank + 1) if 0 <= k < len(spans) and spans[k].doc == first.doc]
            if neighbors:
                p.add([spans[max(neighbors, key=lambda k: scores[k])]], cap, trim=True)

    def packet(self, width, mode, ranks, scores, field_ranks, words, cap):
        p = Packet(self.docs)
        events = []
        if mode == "whole" and len(ranks):
            d = self.spans[width][ranks[0]].doc
            if p.add([Span(d, 0, len(self.docs[d]["text"]))], cap):
                events.append(dict(kind="whole", file=d))
        for idx, field in zip_longest(ranks, field_ranks if mode == "directory" else []):
            if p.used >= cap - 7:
                break
            if idx is not None:
                s = self.spans[width][idx]
                j = self.pick(s, words) if mode in ("same", "directory") else None
                if j is None or not self.bundle(p, s.doc, j, cap, events):
                    self.ordinary(p, width, idx, scores, cap, mode != "flat")
            if field is not None and p.used < cap - 7:
                self.bundle(p, *field, cap, events)
        return dict(blocks=p.blocks, tokens=p.used, events=events, visibleSHA256=sha("\n\n".join(p.parts)))

    def search(self, question, vector):
        words = terms(question)
        lookup_start = time.perf_counter()
        fields = self.field_order(words)
        field_ms = (time.perf_counter() - lookup_start) * 1000
        arms = {}
        for width in WIDTHS:
            start = time.perf_counter()
            scores = self.flat[width].scores(question, vector)
            ranks = np.argsort(-scores, kind="stable")[:SEEDS].tolist()
            rank_ms = (time.perf_counter() - start) * 1000
            modes = ("flat", "near", "whole") if width == 190 else ("flat", "near", "whole", "same", "directory")
            for cap in BUDGETS:
                for mode in modes:
                    start = time.perf_counter()
                    record = self.packet(width, mode, ranks, scores, fields, set(words), cap)
                    record["ms"] = (
                        (time.perf_counter() - start) * 1000 + rank_ms + (field_ms if mode == "directory" else 0)
                    )
                    arms[f"{cap}/{mode}{width}"] = record
        return arms


def run(panel, scoped=False):
    from .freeze import verify

    verify()
    base = OUT / panel
    questions = json.loads((base / "queries.json").read_bytes())
    assert all(set(q) == {"id", "question"} for q in questions)
    directories = {}
    if scoped:
        if not all((OUT / persona / "packets.jsonl.gz").is_file() for persona in PANELS):
            raise RuntimeError("Complete the whole-library retrieval before accepting given-scope metadata")
        base = base / "scoped"
        directories = json.loads((base / "directories.json").read_bytes())
        assert set(directories) == {q["id"] for q in questions}
    temp = base / "receipts"
    temp.mkdir(exist_ok=True)
    with ExitStack() as stack:
        lib = Library(CACHE / "local-index-v1" / panel, stack)
        views = {}
        if scoped:
            from .scoped import restrict

            views = {name: restrict(lib, name, stack) for name in set(directories.values())}
        encoder = stack.enter_context(DenseEncoder())
        for q in questions:
            file = temp / (sha(q["id"]) + ".json.gz")
            if file.exists():
                assert load(file)["id"] == q["id"]
                continue
            t = time.perf_counter()
            vec = encoder.encode([q["question"]], cache=False)[0]
            elapsed = (time.perf_counter() - t) * 1000
            reader = views[directories[q["id"]]] if scoped else lib
            arms = reader.search(q["question"], vec)
            rec = dict(id=q["id"], queryMs=elapsed, arms=arms)
            partial = file.with_suffix(".tmp")
            partial.write_bytes(gzip.compress(wire(rec).encode(), mtime=0))
            partial.replace(file)
    target = base / "packets.jsonl.gz"
    tmp = target.with_suffix(".part")
    with tmp.open("wb") as out, gzip.GzipFile(fileobj=out, mode="wb", mtime=0, filename="") as compressed:
        for q in questions:
            compressed.write((wire(load(temp / (sha(q["id"]) + ".json.gz"))) + "\n").encode())
    tmp.replace(target)
    print(panel, len(questions), "held-out retrievals complete", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=PANELS)
    cli.add_argument("--scoped", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.scoped)
