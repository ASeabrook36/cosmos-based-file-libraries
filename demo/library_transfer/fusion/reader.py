"""Rank original fragments using evidence from differently sized windows, sections and dependencies."""

import re
import time
from collections import Counter

import numpy as np

from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.raw_controls.engine import reciprocal
from demo.library_transfer.reader.engine import Hybrid, terms, tokens

FEATURES = (
    "atom",
    "smallWindow",
    "ordinaryWindow",
    "largeWindow",
    "lexicalCoverage",
    "rareCoverage",
    "prevRaw",
    "nextRaw",
    "structuralUnit",
    "section",
    "document",
    "headingOverlap",
    "dependency",
    "prevStructure",
    "nextStructure",
)
RAW_COUNT = 8


class Fusion:
    def __init__(self, e):
        self.e = e
        self.raw = RawReader(e)
        self.atoms = Hybrid([a.text for a in e.atoms], e.encoder)
        self.words = [set(terms(a.text)) for a in e.atoms]
        self.df = Counter(w for unit in self.words for w in unit)
        self.path_words = [set(terms(" ".join(a.path))) for a in e.atoms]
        self.section_pos = np.array([e.sec_pos[a.doc, a.section] for a in e.atoms])
        self.doc_pos = np.array([e.doc_pos[a.doc] for a in e.atoms])
        self.previous = np.array([max(e.by_doc[a.doc][0], i - 1) for i, a in enumerate(e.atoms)])
        self.following = np.array([min(e.by_doc[a.doc][-1], i + 1) for i, a in enumerate(e.atoms)])
        self.dep = np.array([k in e.dependencies for k in range(len(e.atoms))], dtype=float)
        self.lengths = np.array([tokens(a.text) for a in e.atoms])
        self.incidence = []
        for units in [self.raw.fine, e.flat, self.raw.wide, e.units]:
            members = [[] for _ in e.atoms]
            for i, u in enumerate(units):
                for k in u.keys:
                    members[k].append(i)
            self.incidence.append(members)

    def features(self, query):
        e = self.e
        vec = e.encoder.encode([query], cache=False)[0]
        atoms = reciprocal(self.atoms.scores(query, vec))
        raw = e.flat_index.scores(query, vec)
        windows = []
        for ii, (db, ix) in enumerate(
            zip((self.raw.fine_index, e.flat_index, self.raw.wide_index, e.unit_index), self.incidence, strict=True)
        ):
            rs = reciprocal(raw if ii == 1 else db.scores(query, vec))
            windows.append(np.array([max((rs[i] for i in idxs), default=0) for idxs in ix]))
        small, medium, wide, units = windows
        sect = reciprocal(e.sec_index.scores(query, vec))[self.section_pos]
        doc = reciprocal(e.doc_index.scores(query, vec))[self.doc_pos]
        qw = set(terms(query))
        safe = max(len(qw), 1)
        weights = {w: np.log((len(e.atoms) + 1) / (self.df.get(w, 0) + 1)) + 1 for w in qw}
        total = max(sum(weights.values()), 1)
        common = [qw & ws for ws in self.words]
        lexical = np.array([len(x) / safe for x in common])
        rare = np.array([sum(weights[w] for w in x) / total for x in common])
        heading = np.array([len(qw & words) / safe for words in self.path_words])
        ctx = 0.6 * atoms + 0.4 * medium
        fields = [
            atoms,
            small,
            medium,
            wide,
            lexical,
            rare,
            ctx[self.previous],
            ctx[self.following],
            units,
            sect,
            doc,
            heading,
            self.dep,
            units[self.previous],
            units[self.following],
        ]
        return np.column_stack(fields), np.argsort(-raw, kind="stable")

    def packet(self, q, model, policy="protected", cap=900):
        start = time.perf_counter()
        x, base = self.features(q)
        n = len(model["coef"])
        w = np.asarray(model["coef"])
        scores = x[:, :n] @ w
        ranked = np.argsort(-scores, kind="stable")
        e = self.e
        groups = []
        if policy == "protected":
            groups.append(list(e.flat[base[0]].keys))
        for k in ranked:
            a = e.atoms[k]
            keys = [int(k)]
            if n > RAW_COUNT:
                if k in e.dependencies:
                    keys.insert(0, e.dependencies[k])
                prev = int(self.previous[k])
                if (
                    prev != k
                    and e.atoms[prev].section == a.section
                    and re.match(r"^(?:this|that|these|they|it|however|except|otherwise)\b", a.text, re.I)
                    and self.lengths[prev] <= 105
                ):
                    keys.insert(0, prev)
                if a.head and k != self.following[k] and self.e.atoms[self.following[k]].section == a.section:
                    keys.append(int(self.following[k]))
            groups.append(keys)
            if len(groups) > 100:
                break
        v = compact_locations(e._pack(groups, cap), e.lines)
        return {**v, "retrievalMs": (time.perf_counter() - start) * 1000}

    def close(self):
        self.raw.close()
        self.atoms.db.close()
