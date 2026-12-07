"""Build evidence routes over unique authored titles and their occurrences in source fragments."""

import re
import time
from collections import defaultdict

import numpy as np

from demo.library_transfer.reader.engine import STOP, Hybrid

WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def namewords(s):
    return tuple(WORDS.findall(s.casefold()))


class Names:
    def __init__(self, titles):
        by_alias = defaultdict(set)
        for doc, title in titles.items():
            phrases = {title, re.sub(r"\s+\([^()]+\)\s*$", "", title)}
            for term in phrases:
                parts = namewords(term)
                if not parts or len(parts) > 14 or len(" ".join(parts)) < 4 or (len(parts) == 1 and parts[0] in STOP):
                    continue
                by_alias[parts].add(doc)
        self.term = {p: next(iter(d)) for p, d in by_alias.items() if len(d) == 1}
        self.lengths = {p[0]: [] for p in self.term}
        for p in self.term:
            self.lengths[p[0]].append(len(p))
        self.lengths = {k: sorted(set(v), reverse=True) for k, v in self.lengths.items()}

    def match(self, text):
        ws = namewords(text)
        result = []
        i = 0
        while i < len(ws):
            for n in self.lengths.get(ws[i], []):
                d = self.term.get(ws[i : i + n])
                if d is not None:
                    if d not in result:
                        result.append(d)
                    i += n
                    break
            else:
                i += 1
        return result


class Links:
    def __init__(self, e):
        self.e = e
        self.names = Names(e.titles)
        self.edges = []
        descriptions = []
        for k, a in enumerate(e.atoms):
            if a.head:
                continue
            for dest in self.names.match(a.text):
                if dest == a.doc:
                    continue
                body = [j for j in e.by_doc[dest] if not e.atoms[j].head]
                if not body:
                    continue
                self.edges.append((k, dest))
                descriptions.append(
                    e.titles[a.doc] + "\n" + a.text + "\n" + e.titles[dest] + "\n" + e.atoms[body[0]].text
                )
        self.edge_index = Hybrid(descriptions, e.encoder) if descriptions else None
        self.atom_parents = defaultdict(list)
        for i, u in enumerate(e.flat):
            for k in u.keys:
                self.atom_parents[k].append(i)
        self.per_doc = defaultdict(list)
        for i, u in enumerate(e.units):
            if any(not e.atoms[k].head for k in u.keys):
                self.per_doc[u.doc].append(i)

    def packet(self, q, mode, budget=900):
        start = time.perf_counter()
        e = self.e
        vec = e.encoder.encode([q], cache=False)[0]
        embedded = time.perf_counter()
        raw, flat_order = e._direct(q, vec)
        units = e.unit_index.scores(q, vec)
        named = self.names.match(q)[:4]
        ranked = {}

        def best(doc):
            if doc not in ranked:
                ranked[doc] = sorted(self.per_doc[doc], key=lambda i: -units[i])
            return ranked[doc]

        def group(i):
            keys = e.units[i].keys
            return list(dict.fromkeys([e.dependencies[k] for k in keys if k in e.dependencies] + list(keys)))

        name_groups = [group(best(doc)[0]) for doc in named if best(doc)]
        if not name_groups:
            name_groups = [list(e.flat[flat_order[0]].keys)]
        indirect = []
        if mode == "linked" and self.edge_index:
            edge = self.edge_index.scores(q, vec)
            for j, (k, dest) in enumerate(self.edges):
                src = e.atoms[k].doc
                anchor = max(raw[i] for i in self.atom_parents[k])
                endpoint = units[best(dest)[0]] if best(dest) else 0
                edge[j] = 0.42 * edge[j] + 0.38 * anchor + 0.2 * endpoint
                if named and src in named:
                    edge[j] *= 1.4
            seen = set()
            for j in np.argsort(-edge, kind="stable"):
                k, dest = self.edges[j]
                loc = (e.atoms[k].doc, dest)
                if loc in seen or not best(dest):
                    continue
                seen.add(loc)
                indirect.append([k] + group(best(dest)[0]))
                if len(indirect) >= 3:
                    break
        flat = [list(e.flat[i].keys) for i in flat_order]
        # Keep a normal result and diversify each newly admitted route before expanding its window.
        groups = list(name_groups)
        if indirect:
            groups.append(indirect[0])
        groups += flat[:1] + indirect[1:] + [group(best(doc)[1]) for doc in named if len(best(doc)) > 1] + flat[1:]
        packed = e._pack(groups, budget)
        return {
            **packed,
            "matchedNames": named,
            "retrievalMs": (time.perf_counter() - start) * 1000,
            "queryEmbeddingMs": (embedded - start) * 1000,
        }

    def close(self):
        if self.edge_index:
            self.edge_index.db.close()
