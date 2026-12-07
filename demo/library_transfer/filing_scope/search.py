"""Search the whole filing library with only question text, retaining replayable source coordinates."""

import argparse
import gzip
import json
import os
import sqlite3
import time
from functools import lru_cache

import numpy as np

from demo.library_transfer.claim_evidence.reader import Packet, Span
from demo.library_transfer.eval import study
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import LEXICAL_WEIGHT, terms

from .index import BASE, WIDTHS, dbpath, lock, pages, title
from .policy import resolve
from .prepare import HERE, OUT, TEMP

CAP = 900
DEPTH = 128
MODES = ("ordinary", "primary", "issuer", "anyYear", "filename")


class PageView:
    def __init__(self, docs):
        self.docs = docs

    @lru_cache(maxsize=144)
    def __getitem__(self, address):
        doc, page = address
        d = self.docs[doc]
        return dict(title=title(d) + f" | PDF p.{page + 1}", text=pages(d["gitBlob"])[page])


class Search:
    def __init__(self, width, lexical_only):
        self.width = width
        self.docs = study.read(OUT / "documents.json")
        self.page_view = PageView(self.docs)
        self.db = sqlite3.connect(f"file:{dbpath(width)}?mode=ro", uri=True)
        self.coords = np.asarray(self.db.execute("SELECT doc,page,a,b FROM coords ORDER BY i").fetchall(), dtype=np.int32)
        assert len(self.coords) == study.read(OUT / "lexical-build.json")["widths"][str(width)]["windows"]
        self.vectors = None
        if not lexical_only:
            ready = study.read(OUT / f"dense-build-{width}.json")
            assert ready["windows"] == len(self.coords)
            directory = BASE / f"dense-{width}"
            # Memory maps retain the file-local row order and allow the OS to reclaim cold pages.
            self.vectors = [np.load(directory / f"{i:04}.npy", mmap_mode="r") for i in range(len(self.docs))]

    def scores(self, question, vec):
        start = time.perf_counter()
        n = len(self.coords)
        scores = np.zeros(n)
        if self.vectors is not None:
            cosines = np.concatenate([v @ vec for v in self.vectors])
            order = np.argsort(-cosines, kind="stable")
            scores[order] = (1 - LEXICAL_WEIGHT) / (12 + np.arange(n))
        words = terms(question)[:64]
        if words:
            expr = " OR ".join('"' + word + '"' for word in words)
            matches = self.db.execute("SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (expr,))
            ids = np.fromiter((i - 1 for i, in matches), dtype=np.int64)
            scores[ids] += LEXICAL_WEIGHT / (12 + np.arange(len(ids)))
        order = np.argsort(-scores, kind="stable")
        return scores, order, time.perf_counter() - start

    def pack(self, order, scores, near):
        pk = Packet(self.page_view)
        for j in order[:DEPTH]:
            d = self.coords[j, 0]
            chosen = [j]
            if near:
                others = [k for k in (j-1, j+1) if 0 <= k < len(self.coords) and self.coords[k, 0] == d]
                if others:
                    chosen.append(max(others, key=lambda k: scores[k]))
            for k in chosen:
                doc, pg, a, b = map(int, self.coords[k])
                pk.add([Span((doc, pg), a, b)], CAP, trim=True)
            if pk.used >= CAP - 2:
                break
        return dict(tokens=pk.used, blocks=pk.blocks)

    def outputs(self, order, scores, question):
        modes = MODES if self.width == 190 else ("ordinary",)
        views = {}
        for mode in modes:
            start = time.perf_counter()
            eligible, trace = (None, dict(mode=mode, candidates=len(self.docs))) if mode == "ordinary" else resolve(
                question, self.docs, mode)
            ranking = order if eligible is None else order[np.isin(self.coords[order, 0], eligible)]
            scope_ms = 1000 * (time.perf_counter() - start)
            for near in ((False, True) if mode == "ordinary" else (False,)):
                start = time.perf_counter()
                view = self.pack(ranking, scores, near)
                name = ("near" if near else "flat") if mode == "ordinary" else mode
                view.update(trace=trace, top=[int(v) for v in self.coords[ranking[0],:2]],
                            scopeMS=scope_ms, renderMS=1000*(time.perf_counter()-start))
                views[name] = view
        return views


def dump(path, obj):
    temp = path.with_suffix(".part")
    with gzip.GzipFile(str(temp), "wb", mtime=0) as f:
        f.write(json.dumps(obj, separators=(",",":")).encode())
    os.replace(temp, path)


def run(width, lexical_only):
    kind = "bm25" if lexical_only else "hybrid"
    directory = TEMP / f"{kind}-rank-v2-{width}"
    directory.mkdir(exist_ok=True)
    seal = dict(documents=study.filehash(OUT/"documents.json"), questions=study.filehash(OUT/"questions.json"),
                index=study.filehash(OUT/"lexical-build.json"), search=study.filehash(HERE/"search.py"),
                policy=study.filehash(HERE/"policy.py"), width=width, cap=CAP, rankingDepth=DEPTH, kind=kind)
    if not lexical_only:
        seal["dense"] = study.filehash(OUT/f"dense-build-{width}.json")
    with lock(f"{kind}-{width}-query.lock"):
        study.write_once(directory/"design.json", seal)
        questions = study.read(OUT/"questions.json")
        search = Search(width, lexical_only)
        if lexical_only:
            vectors = [None] * len(questions)
        else:
            with DenseEncoder() as enc:
                enc_start = time.perf_counter()
                vectors = enc.encode([q["question"] for q in questions], cache=False)
                (directory/"query-encode-seconds.txt").write_text(str(time.perf_counter()-enc_start))
        for j, (q, vec) in enumerate(zip(questions, vectors, strict=True)):
            dest = directory / (q["id"] + ".json.gz")
            if dest.exists():
                continue
            scores, order, elapsed = search.scores(q["question"], vec)
            views = search.outputs(order, scores, q["question"])
            # The full ordering is retained locally for independent rank/depth and known-filing evaluation.
            with (directory / (q["id"] + ".npy")).open("wb") as f:
                np.save(f, order.astype(np.int32), allow_pickle=False)
            dump(dest, dict(id=q["id"], lookupSeconds=elapsed, views=views))
            if j % 25 == 0:
                print(kind,width,"question",j + 1,"of",len(questions),flush=True)
        receipts = {q["id"]: study.filehash(directory/(q["id"]+".json.gz")) for q in questions}
        study.write_once(OUT/f"{kind}-search-{width}.json", dict(design=seal, receipts=receipts))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--width", type=int, required=True, choices=WIDTHS)
    p.add_argument("--lexical-only", action="store_true")
    args = p.parse_args()
    run(args.width, args.lexical_only)
