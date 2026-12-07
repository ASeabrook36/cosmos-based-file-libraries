"""Serve one retrieval strategy at a time from a source-spanned library and its verified relationships."""

from time import perf_counter

import numpy as np

from demo.library_transfer.reader.engine import Hybrid

from .reader import Span


class Search:
    def __init__(self, lib, encoder, representations=("flat", "parts"), scope=None):
        self.lib = lib
        self.encoder = encoder
        self.index = {}
        self.ids = {}
        self.build = {}
        self.links = {}
        self.endpoint_documents = set()
        for kind in representations:
            started = perf_counter()
            items = getattr(lib, kind)
            ids = [i for i, v in enumerate(items) if scope is None or v[0].document in scope]
            self.ids[kind] = np.array(ids, dtype=int)
            ix = Hybrid([lib.index_text(items[i]) for i in ids], encoder)
            self.index[kind] = ix
            self.build[kind] = dict(
                seconds=perf_counter() - started,
                records=len(ids),
                vectorBytes=ix.vectors.nbytes,
                lexicalBytes=len(ix.db.serialize()),
            )
        if "parts" in self.ids:
            positions = {value: i for i, value in enumerate(self.ids["parts"])}
            for name, pairs in (("linked", lib.edges), ("relocated", getattr(lib, "placebos", []))):
                self.links[name] = np.array(
                    [(positions[r], positions[p]) for r, p in pairs if r in positions and p in positions], dtype=int
                ).reshape(-1, 2)
            self.endpoint_documents = {
                lib.parts[self.ids["parts"][i]][0].document for i in np.unique(self.links["linked"])
            }

    def close(self):
        for index in self.index.values():
            index.db.close()

    def ordinary(self, method, scores):
        ids = self.ids["flat"]
        order = np.argsort(-scores, kind="stable")
        if method == "flat":
            return [self.lib.flat[ids[j]] for j in order[:180]]
        groups = []
        for j in order[:150]:
            seed = self.lib.flat[ids[j]]
            groups.append(seed)
            adjacent = [
                k for k in (j - 1, j + 1) if 0 <= k < len(ids) and self.lib.flat[ids[k]][0].document == seed[0].document
            ]
            if adjacent:
                best = max(adjacent, key=lambda k: scores[k])
                groups.append(self.lib.flat[ids[best]])
        return groups

    def matched(self, method, scores):
        ids = self.ids["parts"]
        if method == "independent":
            return [self.lib.parts[ids[j]] for j in np.argsort(-scores, kind="stable")[:180]]
        pairs = self.links[method]
        order = np.argsort(-scores[pairs].sum(axis=1), kind="stable")[:180]
        return [self.lib.parts[ids[a]] + self.lib.parts[ids[b]] for a, b in pairs[order]]

    def guarded(self, query, vector, flat_scores):
        ordinary = self.ordinary("flat", flat_scores)
        first_documents = {group[0].document for group in ordinary[:3]}
        if not first_documents.intersection(self.endpoint_documents):
            return ordinary, "flat", "No verified endpoint in the first three passage hits"
        ids = self.ids["parts"]
        scores = self.index["parts"].scores(query, vector)
        order = np.argsort(-scores, kind="stable")
        ranks = np.empty_like(order)
        ranks[order] = np.arange(1, len(order) + 1)
        pairs = self.links["linked"]
        positions = ranks[pairs]
        eligible = pairs[(positions.min(axis=1) <= 3) & (positions.max(axis=1) <= 32)]
        # A graph elsewhere in a mixed library cannot supply a qualifying pair for an unrelated opening.
        eligible = [
            (a, b) for a, b in eligible if any(self.lib.parts[ids[j]][0].document in first_documents for j in (a, b))
        ]
        if not eligible:
            return ordinary, "flat", "No second endpoint independently ranked within the cutoff"
        a, b = max(eligible, key=lambda v: scores[v[0]] + scores[v[1]])
        pair = self.lib.parts[ids[a]] + self.lib.parts[ids[b]]
        return [pair, *ordinary], "linked then flat", "Both endpoints independently matched"

    def retrieve(self, query, method, cap=900, vector=None):
        if method not in ("flat", "nearby", "independent", "relocated", "linked", "guarded") or not 24 <= cap <= 5500:
            raise ValueError("Unknown reader or invalid evidence allowance")
        started = perf_counter()
        if vector is None:
            vector = self.encoder.encode([query], cache=False)[0]
        encoded = perf_counter()
        kind = "flat" if method in ("flat", "nearby", "guarded") else "parts"
        scores = self.index[kind].scores(query, vector)
        route, reason = method, "Requested reader"
        if method == "guarded":
            groups, route, reason = self.guarded(query, vector, scores)
        elif kind == "flat":
            groups = self.ordinary(method, scores)
        else:
            groups = self.matched(method, scores)
        ranked = perf_counter()
        packet = self.lib.pack(groups, cap)
        packed = perf_counter()
        return packet, dict(
            encodeMs=(encoded - started) * 1000,
            rankMs=(ranked - encoded) * 1000,
            packMs=(packed - ranked) * 1000,
            totalMs=(packed - started) * 1000,
            route=route,
            reason=reason,
        )

    def render(self, packet):
        return "\n\n".join(self.lib.card(Span(*s)) for s in packet["ranges"])
