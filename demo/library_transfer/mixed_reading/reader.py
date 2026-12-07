"""Offer one source-backed expansion when original passage search points at the same part of a file."""

from statistics import median
from time import perf_counter

import numpy as np

from demo.library_transfer.linked_tables.shared_vectors import SharedSearch
from demo.library_transfer.reader.engine import Hybrid, tokens

from .sections import displaced


class Reader:
    def __init__(self, library, encoder, headings):
        self.library = library
        self.encoder = encoder
        self.common = SharedSearch(library, encoder)
        self.pieces = {"authored": [], "displaced": []}
        self.costs = {}
        self.candidates = set()
        for doc, spans in headings.items():
            if len(spans) < 3 or median(tokens(library.card(s)) for s in spans) > 300:
                continue
            self.candidates.add(doc)
            self.pieces["authored"].extend(spans)
            self.pieces["displaced"].extend(displaced(doc, spans, library.sources[doc].text))
        self.index = {}
        for k, pieces in self.pieces.items():
            self.index[k] = Hybrid([library.index_text((s,)) for s in pieces], encoder)
            self.costs[k] = [tokens(library.card(s)) for s in pieces]

    def close(self):
        self.common.close()
        for ix in self.index.values():
            ix.db.close()

    def search(self, question, method, cap):
        lib = self.library
        if method not in ("nearby", "linked-nearby", "authored", "displaced"):
            raise ValueError("Unknown reader")
        start = perf_counter()
        v = self.encoder.encode([question], cache=False)[0]
        with self.common.pool.request():
            flat = self.common.index["flat"].scores(question, v)
            near = self.common.ordinary("nearby", flat)
            groups = near
            route = "nearby"
            if method != "nearby":
                linked, path, _ = self.common.guarded(question, v, flat)
                if path != "flat":
                    groups = [linked[0], *near]
                    route = "linked"
                elif method in self.index:
                    initial = [p[0] for p in self.common.ordinary("flat", flat)[:3]]
                    if any(s.document in self.candidates for s in initial):
                        scores = self.index[method].scores(question, v)
                        order = np.argsort(-scores, kind="stable")
                        choice = next((i for i in order if self.costs[method][i] <= min(300, cap // 2)), None)
                        if choice is not None:
                            s = self.pieces[method][choice]
                            if any(x.document == s.document and x.start < s.end and s.start < x.end for x in initial):
                                groups = [(s,), *near]
                                route = method
            packed = lib.pack(groups, cap)
        return dict(**packed, route=route, ms=(perf_counter() - start) * 1000)
