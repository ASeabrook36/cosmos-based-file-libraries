"""Score the original question and its parts over every passage, keeping benchmark labels out of search."""

import argparse
import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.forum.index import DOMAINS, source
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import terms, tokens


def facets(q):
    parts = [s.strip() for s in re.split(r"\n\s*\n|(?<=[.?!])\s+(?=[A-Z0-9])", q)]
    useful = list(dict.fromkeys(s for s in parts if len(terms(s)) >= 3))
    if len(useful) <= 4:
        return useful if len(useful) > 1 else []
    return [useful[0], useful[1], useful[len(useful) // 2], useful[-1]]


class Search:
    def __init__(self, index, enc):
        self.db = sqlite3.connect(index / "passages.sqlite")
        self.vec = np.load(index / "vectors.npy", mmap_mode="r")
        self.encoder = enc
        self.docs = [v[0] for v in self.db.execute("SELECT body FROM files ORDER BY pos")]
        self.spans = np.asarray(self.db.execute("SELECT doc,a,b FROM pointers ORDER BY pos").fetchall())
        self.owners = self.spans[:, 0]
        assert len(self.vec) == len(self.spans)
        sizes = np.bincount(self.owners, minlength=len(self.docs))
        self.adjust = np.sqrt(1 + 0.12 * np.maximum(0, np.log(np.maximum(sizes, 1) / median(sizes))))

    def hybrid(self, query, vector):
        similarity = self.vec @ vector
        order = np.argsort(-similarity, kind="stable")
        scores = np.empty(len(order))
        scores[order] = 0.30 * 12 / (12 + np.arange(len(order)))
        words = terms(query)[:60]
        if words:
            expr = " OR ".join('"' + w + '"' for w in words)
            result = self.db.execute(
                "SELECT rowid FROM lexical WHERE lexical MATCH ? ORDER BY bm25(lexical),rowid LIMIT 800", (expr,)
            )
            ids = np.fromiter((i - 1 for (i,) in result), dtype=int)
            scores[ids] += 0.70 * 12 / (12 + np.arange(len(ids)))
        return scores

    def parent(self, scores):
        peak = np.zeros(len(self.docs))
        np.maximum.at(peak, self.owners, scores)
        return (peak / self.adjust)[self.owners]

    def pack(self, order, nearby):
        candidates = []
        for i in order[:35]:
            candidates.append(int(i))
            if nearby:
                candidates.extend(
                    j for j in (i - 1, i + 1) if 0 <= j < len(self.owners) and self.owners[j] == self.owners[i]
                )
        covered = defaultdict(list)
        sources, display = [], []
        for i in dict.fromkeys(candidates):
            d, lo, hi = map(int, self.spans[i])
            for a, b in covered[d]:
                if a <= lo < b:
                    lo = b
                if a < hi <= b:
                    hi = a
            if hi <= lo:
                continue

            def render(end, doc=d, start=lo):
                return f"[S{doc}@{start}-{end}]\n" + self.docs[doc][start:end]

            prefix = "\n\n".join(display) + ("\n\n" if display else "")
            if tokens(prefix + render(hi)) > 900:
                a, b = lo, hi
                while b - a > 1:
                    mid = (a + b) // 2
                    if tokens(prefix + render(mid)) <= 900:
                        a = mid
                    else:
                        b = mid
                hi = a
                if hi - lo < 22:
                    break
            text = render(hi)
            assert tokens(prefix + text) <= 900
            display.append(text)
            sources.append(dict(d=d, a=lo, b=hi))
            covered[d].append((lo, hi))
            if tokens(prefix + text) > 875:
                break
        return {"sources": sources, "tokens": tokens("\n\n".join(display))}

    def outputs(self, q):
        pieces = facets(q)
        qs = [q, *pieces]
        started = time.perf_counter()
        vecs = self.encoder.encode([q], cache=False)
        raw = self.hybrid(q, vecs[0])
        original_ms = (time.perf_counter() - started) * 1000
        t = time.perf_counter()
        subs = (
            [self.hybrid(s, v) for s, v in zip(pieces, self.encoder.encode(pieces, cache=False), strict=True)]
            if pieces
            else [raw]
        )
        facets_ms = (time.perf_counter() - t) * 1000
        local = 0.66 * raw + 0.34 * np.max(subs, axis=0)
        t = time.perf_counter()
        peak = self.parent(raw)
        peak_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        agreement = np.mean([self.parent(v) for v in subs], axis=0)
        structural_ms = (time.perf_counter() - t) * 1000
        methods = [
            ("flat", raw, False, original_ms),
            ("nearby", raw, True, original_ms),
            ("facets", local, False, original_ms + facets_ms),
            ("parentMax", 0.7 * raw + 0.3 * peak, False, original_ms + peak_ms),
            ("parentAgreement", 0.7 * local + 0.3 * agreement, False, original_ms + facets_ms + structural_ms),
            ("parentAgreementNearby", 0.7 * local + 0.3 * agreement, True, original_ms + facets_ms + structural_ms),
        ]
        result = {}
        for name, scores, near, prior in methods:
            t = time.perf_counter()
            order = np.argsort(-scores, kind="stable")
            seen = {}
            for i in order:
                seen[int(self.owners[i])] = True
                if len(seen) == 10:
                    break
            v = self.pack(order, near)
            result[name] = {**v, "rankedFiles": list(seen), "retrievalMs": prior + (time.perf_counter() - t) * 1000}
        return result, len(qs) - 1


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("data", "index", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--domain", choices=DOMAINS, required=True)
    a = c.parse_args()
    d = a.domain
    a.out.mkdir(exist_ok=True, parents=True)
    stat = study.read(a.index / d / "index.json")
    cases, source_sha = source(a.data, "examples", d)
    rows = cases.select(["id", "query", "excluded_ids"]).to_pylist()
    assert all(r["excluded_ids"] == ["N/A"] for r in rows)
    seal = {
        "implementation": study.filehash(Path(__file__)),
        "ingestion": stat["implementation"],
        "protocol": study.filehash(Path(__file__).with_name("protocol.md")),
        "sourceQuestions": source_sha,
        "sourceLibrary": stat["sourceSHA256"],
        "questions": len(rows),
        "index": stat,
    }
    study.write_once(a.out / "design.json", seal)
    outputs = []
    with DenseEncoder() as enc:
        pipeline = Search(a.index / d, enc)
        for r in rows:
            views, k = pipeline.outputs(r["query"])
            outputs.append(dict(id=r["id"], facets=k, arms=views))
        pipeline.db.close()
    study.write_once(a.out / "rankings.json", outputs)


if __name__ == "__main__":
    main()
