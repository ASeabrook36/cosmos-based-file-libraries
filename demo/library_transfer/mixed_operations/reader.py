"""One question-only index over all source types, with original coordinates and per-hit operations."""

import argparse
import bisect
import gzip
import hashlib
import json
import sqlite3
import time
from collections import defaultdict
from copy import copy
from pathlib import Path

import numpy as np

from demo.library_transfer.claim_evidence.reader import BatchEncoder, Packet, Span
from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, terms, tokens

from .prose import HERE, OUT

CAP = 1900
INITIAL = 900
WIDTHS = (190, 425)
STATIC = ("flat190", "near190", "flat425", "near425", "whole425")
CACHE = Path("/private/tmp/library-public-bench/mixed-operations-vectors.sqlite")


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def load(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)


def store(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert load(path) == value
        return
    tmp = path.with_suffix(".part")
    tmp.write_bytes(gzip.compress(wire(value).encode(), mtime=0))
    tmp.replace(path)


def cell(v):
    if v is None:
        return "NULL"
    if isinstance(v, str) and not any(c in v for c in "\r\n\t"):
        return v
    return wire(v)


def sources(panel):
    base = OUT / panel
    docs = []
    for family in ("prose", "version"):
        folder = base / family
        for d in study.read(folder / "documents.json"):
            raw = (folder / d["textPath"]).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            assert digest == d["sha256"]
            docs.append(
                dict(
                    id=d["id"],
                    title=d["title"],
                    text=raw.decode(),
                    revision=digest,
                    series=d.get("seriesId"),
                    version=d.get("version"),
                    family=family,
                )
            )
    for d in study.read(base / "table" / "sources.json"):
        rows = [d["columns"], *d["rows"]]
        text = "\n".join("\t".join(cell(v) for v in r) for r in rows)
        docs.append(
            dict(
                id=d["id"],
                title=d["title"],
                text=text,
                revision=d["revision"],
                table=d,
                series=None,
                version=None,
                family="table",
            )
        )
    docs.sort(key=lambda d: sha("neutral-source-order/" + d["id"]))
    assert len({d["id"] for d in docs}) == len(docs)
    for d in docs:
        label = d["title"]
        if d["version"] and str(d["version"]) not in label:
            label += " | " + str(d["version"])
        d["title"] = label
    return docs


def questions(panel):
    base = OUT / panel
    raw = [
        q
        for f, n in (("prose", "questions.json"), ("table", "neutral.json"), ("version", "questions.json"))
        for q in study.read(base / f / n)
    ]
    assert len(raw) == 24 and len({q["id"] for q in raw}) == 24
    return sorted(({k: q[k] for k in ("id", "question")} for q in raw), key=lambda x: sha(x["id"]))


def fork(pk):
    other = Packet(pk.pages)
    other.parts = pk.parts.copy()
    other.blocks = pk.blocks.copy()
    other.seen = defaultdict(list, {k: list(v) for k, v in pk.seen.items()})
    other.used = pk.used
    return other


def view(pk):
    text = "\n\n".join(pk.parts)
    assert pk.used == tokens(text)
    return dict(text=text, tokens=pk.used, sha=sha(text), blocks=pk.blocks)


class Ranker:
    def __init__(self, docs, width, encoder):
        self.docs = docs
        self.sources = [Source(d["text"]) for d in docs]
        self.spans = []
        texts = []
        for i, (doc, src) in enumerate(zip(docs, self.sources, strict=True)):
            for n in src.windows(width, width // 10):
                value = doc["text"][n.lo : n.hi]
                if value.strip():
                    self.spans.append(Span(i, n.lo, n.hi))
                    texts.append(doc["title"] + "\n" + value)
        self.hybrid = bool(encoder)
        if encoder:
            ix = Hybrid(texts, BatchEncoder(encoder))
            self.db, self.vectors = ix.db, ix.vectors
        else:
            self.db = sqlite3.connect(":memory:")
            self.db.execute("CREATE VIRTUAL TABLE item USING fts5(body,tokenize='porter unicode61')")
            self.db.executemany("INSERT INTO item(rowid,body) VALUES(?,?)", enumerate(texts, 1))
            self.db.commit()
        self.stats = dict(
            windows=len(texts), lexicalBytes=len(self.db.serialize()), vectorBytes=self.vectors.nbytes if encoder else 0
        )

    def scores(self, q, vec=None):
        if self.hybrid:
            return Hybrid.scores(self, q, vec)
        scores = np.zeros(len(self.spans))
        words = terms(q)[:64]
        if words:
            expr = " OR ".join('"' + w + '"' for w in words)
            rows = self.db.execute("SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (expr,))
            for i, (j,) in enumerate(rows):
                scores[j - 1] = 1 / (12 + i)
        return scores

    def pack(self, scores, order, cap, near=False, whole=False):
        pk = Packet(self.docs)
        if whole:
            d = self.spans[order[0]].doc
            pk.add([Span(d, 0, len(self.docs[d]["text"]))], cap)
        for j in order[:128]:
            d = self.spans[j].doc
            chosen = [j]
            if near:
                neighbors = [k for k in (j - 1, j + 1) if 0 <= k < len(self.spans) and self.spans[k].doc == d]
                if neighbors:
                    chosen.append(max(neighbors, key=lambda n: scores[n]))
            for k in chosen:
                pk.add([self.spans[k]], cap, trim=True)
            if pk.used >= cap - 2:
                break
        return pk

    def options(self, pk, order):
        offers = []
        seen = set()
        for j in order:
            s = self.spans[j]
            if s.doc in seen:
                continue
            seen.add(s.doc)
            doc = self.docs[s.doc]
            src = self.sources[s.doc]
            left = bisect.bisect_right(src.chars, s.start) - 1
            right = bisect.bisect_left(src.chars, s.end)
            bounds = (src.chars[max(0, left - 450)], src.chars[min(len(src.chars) - 1, right + 450)])
            near = fork(pk)
            near.add([Span(s.doc, *bounds)], CAP, trim=True)
            full = fork(pk)
            entire = Span(s.doc, 0, len(doc["text"]))
            covered = sum(b - a for a, b in full.seen[s.doc]) == len(doc["text"])
            fits = covered or full.add([entire], CAP)
            common = dict(hit=len(offers) + 1, title=doc["title"], actions=["nearby"] + (["whole"] if fits else []))
            extra = copy(common)
            extra["actions"] = common["actions"].copy()
            if doc["series"]:
                extra["actions"].append("list_editions")
            if "table" in doc:
                extra["actions"].append("calculate")
                extra["columns"] = doc["table"]["columns"]
                extra["dataRows"] = len(doc["table"]["rows"])
            offers.append(
                dict(
                    id=doc["id"],
                    anchor=[s.start, s.end],
                    ordinary=common,
                    specialized=extra,
                    nearby=view(near),
                    whole=view(full) if fits else None,
                )
            )
            if len(offers) == 3:
                break
        return offers


def run(panel, kind):
    base = OUT / panel
    dest = base / kind
    dest.mkdir(exist_ok=True)
    docs = sources(panel)
    qs = questions(panel)
    files = [
        base / "prose/documents.json",
        base / "prose/questions.json",
        base / "version/documents.json",
        base / "version/questions.json",
        base / "table/sources.json",
        base / "table/neutral.json",
        HERE / "protocol.md",
        HERE / "reader.py",
    ]
    doc_seal = {d["id"]: sha(d["text"]) for d in docs}
    study.write_once(
        dest / "search-lock.json",
        dict(files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files}, originals=doc_seal, kind=kind),
    )
    if (dest / "complete.json").exists():
        done = study.read(dest / "complete.json")
        assert all(study.filehash(dest / (q + ".json.gz")) == h for q, h in done["receipts"].items())
        return
    out = {q["id"]: dict(id=q["id"], static={}, lookupMS={}) for q in qs}
    encoder = DenseEncoder(CACHE) if kind == "hybrid" else None
    stats = {}
    try:
        qvecs = encoder.encode([q["question"] for q in qs]) if encoder else [None] * len(qs)
        for w in WIDTHS:
            started = time.perf_counter()
            ranker = Ranker(docs, w, encoder)
            stats[str(w)] = {**ranker.stats, "buildSeconds": time.perf_counter() - started}
            try:
                for q, vec in zip(qs, qvecs, strict=True):
                    rec = out[q["id"]]
                    now = time.perf_counter()
                    score = ranker.scores(q["question"], vec)
                    order = np.argsort(-score, kind="stable")
                    rec["lookupMS"][str(w)] = 1000 * (time.perf_counter() - now)
                    for near in (False, True):
                        pk = ranker.pack(score, order, CAP, near=near)
                        rec["static"][("near" if near else "flat") + str(w)] = view(pk)
                    if w == 425:
                        rec["static"]["whole425"] = view(ranker.pack(score, order, CAP, near=True, whole=True))
                        initial = ranker.pack(score, order, INITIAL)
                        rec["initial"] = view(initial)
                        rec["offers"] = ranker.options(initial, order)
            finally:
                ranker.db.close()
            print(panel, kind, w, stats[str(w)]["windows"], flush=True)
    finally:
        if encoder:
            encoder.close()
    # Elapsed measurements are first-run receipts. Only write them after both widths complete.
    if not (dest / "complete.json").exists():
        for q, r in out.items():
            path = dest / (q + ".json.gz")
            if path.exists():
                previous = load(path)
                r["lookupMS"] = previous["lookupMS"]
            store(path, r)
        study.write_once(
            dest / "complete.json",
            dict(
                stats=stats,
                receipts={k: study.filehash(dest / (k + ".json.gz")) for k in out},
                documentOrder=[d["id"] for d in docs],
                sources=len(docs),
                characters=sum(len(d["text"]) for d in docs),
            ),
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=["A", "B"])
    cli.add_argument("kind", choices=["bm25", "hybrid"])
    args = cli.parse_args()
    run(args.panel, args.kind)
