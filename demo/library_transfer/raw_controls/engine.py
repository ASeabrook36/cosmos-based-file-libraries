"""Rank long passages or combine fixed-width passage scales. Ignore authored boundaries and dependencies."""

import time
from collections import defaultdict

import numpy as np

from demo.library_transfer.reader.engine import Hybrid, tokens, windows

ARMS = ("raw425", "raw425_neighbor", "raw_multiscale")


def reciprocal(scores):
    order = np.argsort(-scores, kind="stable")
    values = np.empty(len(order))
    values[order] = 12 / (12 + np.arange(len(order)))
    return values


class RawReader:
    def __init__(self, engine):
        self.engine = engine
        self.fine, self.fine_index = self._index(125, 26)
        self.wide, self.wide_index = self._index(425, 85)
        owners = defaultdict(list)
        for j, u in enumerate(self.wide):
            for k in u.keys:
                owners[k].append(j)
        self.parents = []
        self.children = defaultdict(list)
        for i, u in enumerate(self.fine):
            overlaps = defaultdict(int)
            cost = 0
            for k in u.keys:
                n = tokens(engine.atoms[k].text)
                cost += n
                for j in owners[k]:
                    overlaps[j] += n
            owners_of_unit = [j for j, n in overlaps.items() if 2 * n >= cost] or [max(overlaps, key=overlaps.get)]
            self.parents.append(owners_of_unit)
            for j in owners_of_unit:
                self.children[j].append(i)

    def _index(self, size, overlap):
        e = self.engine
        chunks = [e._unit(keys) for doc_keys in e.by_doc.values() for keys in windows(doc_keys, e.atoms, size, overlap)]
        index = Hybrid([e.label(u.doc) + "\n" + u.text for u in chunks], e.encoder)
        return chunks, index

    def _multiscale(self, query, vector, wide):
        fine = reciprocal(self.fine_index.scores(query, vector))
        wide = reciprocal(wide)
        fs = np.array([0.6 * fine[i] + 0.4 * max(wide[j] for j in js) for i, js in enumerate(self.parents)])
        ws = np.array(
            [0.6 * wide[j] + 0.4 * max((fine[i] for i in self.children[j]), default=0.0) for j in range(len(wide))]
        )
        order = np.argsort(-fs, kind="stable")
        broad = int(np.argmax(ws))
        return [self.fine[order[0]].keys, self.wide[broad].keys, *[self.fine[i].keys for i in order[1:]]]

    def packet(self, query, arm, budget=900):
        if arm not in ARMS or not query.strip() or not 48 <= budget <= 6000:
            raise ValueError("Invalid raw control arm, question or token budget")
        start = time.perf_counter()
        vector = self.engine.encoder.encode([query], cache=False)[0]
        embedded = time.perf_counter()
        wide = self.wide_index.scores(query, vector)
        if arm == "raw_multiscale":
            groups = self._multiscale(query, vector, wide)
        else:
            groups = []
            for i in np.argsort(-wide, kind="stable"):
                hit = self.wide[i]
                groups.append(hit.keys)
                if arm == "raw425_neighbor":
                    neighbors = [j for j in (i - 1, i + 1) if 0 <= j < len(wide) and self.wide[j].doc == hit.doc]
                    if neighbors:
                        best = max(neighbors, key=lambda j: wide[j])
                        groups.append(self.wide[best].keys)
        v = self.engine._pack(groups, budget)
        return {**v, "retrievalMs": (time.perf_counter() - start) * 1000, "queryEmbeddingMs": (embedded - start) * 1000}

    def close(self):
        self.fine_index.db.close()
        self.wide_index.db.close()
