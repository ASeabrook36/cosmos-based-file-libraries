"""Original text receipts, learned path weights and a same-file displaced-path control."""

from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import Engine, Hybrid, windows
from demo.library_transfer.sparse_intake.trial import rerank_scores

HERE = Path(__file__).parent
OUT = study.RECORDS / "learned-sparse-fields"
CACHE = Path("/private/tmp/library-public-bench")
MODEL = CACHE / "sparse-doc"
PANELS = {
    "U1": "unscoped/U1",
    "U2": "unscoped/U2",
    "TechA": "techqa-direct-sections/A",
    "TechB": "techqa-direct-sections/B",
    "Public40": "menu-public-files",
}


class Sources(Engine):
    """Reuse original ingestion and packing, without building benchmark-only retrieval indexes."""

    def __init__(self, directory):
        self.corpus = directory
        self.atoms, self.flat, self.units = [], [], []
        self.lines, self.digests, self.sections, self.by_doc, self.titles, self.dependencies = {}, {}, {}, {}, {}, {}
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".txt", ".md", ".markdown"}:
                self._ingest(path)
        self.wide = [self._unit(g) for keys in self.by_doc.values() for g in windows(keys, self.atoms, 425, 85)]


def paths(source):
    texts = [""]
    codes = {"": 0}
    member = []
    by_doc = defaultdict(list)
    for i, u in enumerate(source.flat):
        middle = source.atoms[u.keys[len(u.keys) // 2]]
        heading = " / ".join(
            dict.fromkeys(s for s in middle.path if s and s.casefold() != source.titles[u.doc].casefold())
        )
        if heading not in codes:
            codes[heading] = len(texts)
            texts.append(heading)
        member.append(codes[heading])
        by_doc[u.doc].append(i)
    real = np.array(member, dtype=np.int32)
    wrong = real.copy()
    for ix in by_doc.values():
        wrong[ix] = np.roll(real[ix], len(ix) // 2)
    return texts, real, wrong


class SparseIndex:
    """CSR by vocabulary term. Store nonempty term IDs, compact offsets, passage IDs and weights."""

    def __init__(self, terms, offsets, rows, weights, n):
        self.terms, self.offsets, self.rows, self.weights = terms, offsets, rows, weights
        self.n = n
        self.lookup = {int(v): i for i, v in enumerate(terms)}

    @classmethod
    def encode(cls, pairs):
        by_term = defaultdict(list)
        for i, (ids, weights) in enumerate(pairs):
            for term, w in zip(ids, weights, strict=True):
                if w:
                    by_term[int(term)].append((i, w))
        terms = np.asarray(sorted(by_term), dtype="<u2")
        offsets = [0]
        rows = []
        vals = []
        for term in terms:
            entries = by_term[int(term)]
            rows.extend(i for i, _ in entries)
            vals.extend(v for _, v in entries)
            offsets.append(len(rows))
        return cls(
            terms,
            np.asarray(offsets, dtype="<u4"),
            np.asarray(rows, dtype="<u4"),
            np.asarray(vals, dtype="<f4"),
            len(pairs),
        )

    def write(self, path):
        if path.exists():
            old = type(self).read(path)
            assert self.n == old.n and all(
                np.array_equal(getattr(self, k), getattr(old, k)) for k in ("terms", "offsets", "rows", "weights")
            )
        else:
            with path.open("wb") as f:
                np.savez(
                    f, terms=self.terms, offsets=self.offsets, rows=self.rows, weights=self.weights, n=np.array(self.n)
                )

    @classmethod
    def read(cls, path):
        with np.load(path, allow_pickle=False) as z:
            return cls(*(z[k] for k in ("terms", "offsets", "rows", "weights")), int(z["n"]))

    def score(self, query):
        out = np.zeros(self.n)
        for t, w in zip(*query, strict=True):
            j = self.lookup.get(t)
            if j is not None and w:
                a, b = self.offsets[j : j + 2]
                out[self.rows[a:b]] += self.weights[a:b] * w
        return out


def ranked(score):
    return np.argsort(-score, kind="stable")


def method_scores(hyb, sparse, concat, learned, literal, assigned, displaced):
    base = 0.55 * rerank_scores(sparse) + 0.45 * rerank_scores(hyb)
    score = {
        "hybrid": hyb,
        "sparse": sparse,
        "plainFusion": base,
        "concat": concat,
        "concatFusion": 0.55 * rerank_scores(concat) + 0.45 * rerank_scores(hyb),
    }
    for m, values, code in (
        ("learnedPath", learned, assigned),
        ("literalPath", literal, assigned),
        ("displacedPath", learned, displaced),
    ):
        norm = values[code]
        maximum = norm.max(initial=0)
        score[m] = base * (1 + 0.25 * norm / maximum) if maximum > 0 else base
    return score


class FixedVectors:
    def __init__(self, vectors):
        self.vectors = vectors

    def encode(self, texts):
        assert len(texts) == len(self.vectors)
        return self.vectors


class ScopedHybrid:
    def __init__(self, texts, docs, enc):
        self.indices = {}
        self.texts = texts
        self.docs = np.array(docs)
        self.main = Hybrid(texts, enc)

    def scores(self, query, vector, doc):
        if doc is None:
            return np.arange(len(self.docs)), self.main.scores(query, vector)
        if doc not in self.indices:
            ix = np.flatnonzero(self.docs == doc)
            self.indices[doc] = ix, Hybrid([self.texts[i] for i in ix], FixedVectors(self.main.vectors[ix]))
        ix, index = self.indices[doc]
        return ix, index.scores(query, vector)

    def close(self):
        self.main.db.close()
        for _, index in self.indices.values():
            index.db.close()
