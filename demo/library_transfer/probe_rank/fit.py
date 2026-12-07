"""Fit a small passage-ranking model to exact source examples from the indexed revision."""

import argparse
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import terms
from demo.library_transfer.rerank.packets import flat_groups
from demo.library_transfer.scoped.reader import ScopedLibrary

HERE = Path(__file__).resolve().parent
FEATURES = ["lexicalRank", "semanticRank", "termCoverage", "fileBestOrdinary", "subpassage", "section", "outline"]
PRIOR = np.array([0.62, 0.30, 0.05, 0.03, 0.0, 0.0, 0.0])


def reciprocal(scores):
    order = np.argsort(-scores, kind="stable")
    result = np.empty(len(order))
    # Give identical scores the same feature even when most candidates tie.
    _, first = np.unique(-scores[order], return_index=True)
    ranks = np.maximum.accumulate(np.where(np.isin(np.arange(len(order)), first), np.arange(len(order)), 0))
    result[order] = 12 / (12 + ranks)
    return result


class Features:
    def __init__(self, engine):
        self.e = engine
        self.term_sets = [set(terms(p.text)) for p in engine.flat]
        self.flat_docs = np.array([engine.doc_pos[p.doc] for p in engine.flat])
        self.passage_sections = [
            np.array(sorted({engine.sec_pos[p.doc, engine.atoms[k].section] for k in p.keys})) for p in engine.flat
        ]
        self.parents = np.array([(i, j) for i, js in enumerate(engine.flat_parents) for j in js], dtype=int)

    def ordinary(self, q, vector):
        e = self.e
        words = terms(q)[:64]
        index = e.flat_index
        lexical = np.zeros(len(e.flat))
        if words:
            expression = " OR ".join('"' + w + '"' for w in words)
            matches = index.db.execute(
                "SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (expression,)
            )
            for i, (row,) in enumerate(matches):
                lexical[row - 1] = 12 / (12 + i)
        semantic = reciprocal(index.vectors @ vector)
        covered = np.array([len(set(words) & s) / max(1, len(words)) for s in self.term_sets])
        best = np.zeros(len(e.docs))
        np.maximum.at(best, self.flat_docs, 0.7 * lexical + 0.3 * semantic)
        return np.column_stack((lexical, semantic, covered, best[self.flat_docs]))

    def structural(self, q, vector):
        e = self.e
        u = reciprocal(e.unit_index.scores(q, vector))
        sec = reciprocal(e.sec_index.scores(q, vector))
        doc = reciprocal(e.doc_index.scores(q, vector))
        unit = np.zeros(len(e.flat))
        if len(self.parents):
            i, j = self.parents.T
            np.maximum.at(unit, j, u[i])
        return np.column_stack((unit, [max(sec[s]) for s in self.passage_sections], doc[self.flat_docs]))

    def positives(self, excerpts):
        e = self.e
        out = set()
        for i, p in enumerate(e.flat):
            for v in excerpts:
                if v["document"] != p.doc or not p.start <= v["line"] <= p.end:
                    continue
                parts = [e.atoms[k] for k in p.keys if e.atoms[k].line == v["line"]]
                if parts and min(a.a for a in parts) <= v["start"] and max(a.b for a in parts) >= v["end"]:
                    out.add(i)
                    break
        return sorted(out)


def fit(pairs, width):
    prior = PRIOR[:width].copy()
    weights = prior.copy()
    # Each synthetic question has equal weight however many passages its quotes occupy.
    for _ in range(160):
        grad = 0.55 * (weights - prior)
        for pair in pairs:
            d = pair[:, :width]
            grad -= (d / (1 + np.exp(np.clip(5 * (d @ weights), -35, 35)))[:, None]).mean(axis=0) * 5 / len(pairs)
        weights = np.clip(weights - 0.075 * grad, 0, 3)
    return weights


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for name in ("fixture", "probes", "questions", "cache", "out"):
        c.add_argument("--" + name, required=True, type=Path)
    c.add_argument("--scope", required=True, choices=("library", "named"))
    a = c.parse_args()
    out = a.out
    out.mkdir(exist_ok=True)
    design = study.read(a.probes / "design.json")
    assert all(study.filehash(a.fixture / "corpus" / p) == h for p, h in design["files"].items())
    probes = study.read(a.probes / "probes.json")
    meta = a.fixture / "provenance.json"
    titles = study.read(meta).get("files", {}) if meta.exists() else {}
    source_lock = {str(p): study.filehash(p) for p in (HERE / "fit.py", HERE / "protocol.md", a.probes / "probes.json")}
    with DenseEncoder(a.cache) as enc:
        lib = ScopedLibrary(a.fixture / "corpus", enc, titles)
        source = {}

        def get(doc):
            if doc not in source:
                source[doc] = Features(lib.get_engine(doc))
            return source[doc]

        try:
            pairs = []
            for p in probes:
                obj = get(p["document"] if a.scope == "named" else None)
                q = p["question"]
                v = enc.encode([q], cache=False)[0]
                x = np.column_stack((obj.ordinary(q, v), obj.structural(q, v)))
                pos = obj.positives(p["required"])
                if not pos:
                    continue
                candidates = {int(i) for top in np.argsort(-x, axis=0, kind="stable")[:12].T for i in top}
                neg = sorted(candidates - set(pos))
                if neg:
                    pairs.append((x[pos, None, :] - x[neg][None, :, :]).reshape(-1, x.shape[1]))
            if not pairs:
                raise ValueError("No source-verified training pairs")
            raw, structure = [fit(pairs, n) for n in (4, 7)]
            study.write_once(
                out / "model.json",
                dict(
                    files=source_lock,
                    features=FEATURES,
                    raw=raw.tolist(),
                    structured=structure.tolist(),
                    usable=len(pairs),
                    probes=len(probes),
                    sourceRevisions=lib.global_index.digests,
                ),
            )
            # The human questions are only opened once the two ranking models are fixed.
            rows = []
            timings = defaultdict(list)
            for row in study.read(a.questions):
                assert set(row) == {"id", "question"}
                q = row["question"]
                resolved = lib.resolver.resolve(q) if a.scope == "named" else None
                if resolved:
                    q = resolved.query
                obj = get(resolved.document if resolved else None)
                begin = time.perf_counter()
                v = enc.encode([q], cache=False)[0]
                ordinary = obj.ordinary(q, v)
                middle = time.perf_counter()
                x = np.column_stack((ordinary, obj.structural(q, v)))
                structural_ms = (time.perf_counter() - middle) * 1000
                ordinary_ms = (middle - begin) * 1000
                arms = {}
                for method, scores, delta in [
                    ("rawFit", ordinary @ raw, 0),
                    ("structFit", x @ structure, structural_ms),
                ]:
                    for near in (False, True):
                        name = method + ("Nearby" if near else "")
                        t = time.perf_counter()
                        order = np.argsort(-scores, kind="stable")
                        view = obj.e._pack(flat_groups(obj.e, order, near), 900)
                        elapsed = ordinary_ms + delta + (time.perf_counter() - t) * 1000
                        arms[name] = view
                        timings[name].append(elapsed)
                rows.append({**row, "arms": arms})
            study.write_once(out / "views.json", rows)
            if not (out / "latency.json").exists():
                study.write_once(out / "latency.json", dict(timings))
        finally:
            lib.close()


if __name__ == "__main__":
    main()
