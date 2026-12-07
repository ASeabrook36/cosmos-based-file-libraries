"""Search offline predicted questions, optionally opening related original sections with matching intents."""

import time
from collections import Counter, defaultdict

import numpy as np

from demo.library_transfer.reader.engine import Hybrid, terms, tokens


class LocalIndex:
    def __init__(self, e, inputs, outputs):
        self.e = e
        self.index = {}
        self.rows = {}
        matches = defaultdict(list)
        generated = {z["id"]: z["queries"] for z in outputs}
        for r in inputs:
            matches[r["id"].split("/")[0], r["document"]].append(r)
        for k, units in [("raw", e.flat), ("structure", e.units)]:
            doc_seq = Counter()
            items = []
            text = []
            for u in units:
                row = matches[k, u.doc][doc_seq[u.doc]]
                doc_seq[u.doc] += 1
                if row["revision"] != e.digests[u.doc] or not row["indexText"].endswith(u.text):
                    raise ValueError("Revision or source mapping changed")
                aliases = generated[row["id"]]
                items.append(aliases)
                text.append(e.titles[u.doc] + "\n" + "\n".join(aliases))
            self.rows[k] = items
            self.index[k] = Hybrid(text, e.encoder)
        # Retain only reciprocal within-file matches with (a) separate source headings, (b) substantive lexical support.
        # The link is a navigation suggestion. It never supplies factual answer text.
        self.pairs = {}
        tags = [set(terms(" ".join(x))) for x in self.rows["structure"]]
        tokens_by_doc = defaultdict(Counter)
        docs = defaultdict(list)
        for i, u in enumerate(e.units):
            tokens_by_doc[u.doc].update(tags[i])
            docs[u.doc].append(i)
        vectors = self.index["structure"].vectors
        for doc, ids in docs.items():
            freq = tokens_by_doc[doc]
            top = {}
            arr = np.array(ids)
            for start in range(0, len(ids), 80):
                batch = arr[start : start + 80]
                scores = vectors[batch] @ vectors[arr].T
                for pos, i in enumerate(batch):
                    i = int(i)
                    same = [int(j) for j in np.argsort(-scores[pos], kind="stable")[:20]]
                    for j in same:
                        jpos = j
                        j = int(arr[jpos])
                        if scores[pos, jpos] < 0.73:
                            break
                        if i == j or e.units[i].section == e.units[j].section:
                            continue
                        shared = tags[i] & tags[j]
                        if not any(len(t) > 2 and freq[t] < max(4, len(ids) * 0.20) for t in shared):
                            continue
                        top[i] = j
                        break
            self.pairs.update({i: j for i, j in top.items() if top.get(j) == i})
        self.stats = {
            "rawWindows": len(e.flat),
            "structureUnits": len(e.units),
            "reciprocalPairs": len(self.pairs) // 2,
        }

    def packet(self, q, mode, cap=900):
        e = self.e
        t = time.perf_counter()
        v = e.encoder.encode([q], cache=False)[0]
        raw, flat = e._direct(q, v)
        if mode in {"rawQuery", "rawQueryNear"}:
            alias = self.index["raw"].scores(q, v)
            rank = np.argsort(-(0.54 * raw + 0.46 * alias), kind="stable")
            groups = []
            for i in rank:
                u = e.flat[i]
                keys = list(u.keys)
                if mode == "rawQueryNear":
                    bounds = e.by_doc[u.doc]
                    keys = list(range(max(bounds[0], keys[0] - 2), min(bounds[-1], keys[-1] + 2) + 1))
                groups.append(keys)
        else:
            base = e._structured(q, v, raw)
            bs = np.zeros(len(base))
            bs[base] = 1 / (12 + np.arange(len(base)))
            alias = self.index["structure"].scores(q, v)
            rank = np.argsort(-(0.54 * bs + 0.46 * alias), kind="stable")
            groups = []
            for i in rank:
                u = e.units[i]
                keys = list(u.keys)
                hdr = [e.dependencies[k] for k in keys if k in e.dependencies]
                groups.append(list(dict.fromkeys([*hdr, *keys])))
                if mode == "localLinked" and i in self.pairs:
                    linked = e.units[self.pairs[i]]
                    if tokens(linked.text) <= 175:
                        groups.append(
                            [
                                *dict.fromkeys(e.dependencies[k] for k in linked.keys if k in e.dependencies),
                                *linked.keys,
                            ]
                        )
            if mode not in {"localQuery", "localLinked"}:
                raise ValueError("Unknown local catalogue mode")
        result = e._pack(groups, cap)
        result["retrievalMs"] = 1000 * (time.perf_counter() - t)
        return result

    def close(self):
        for index in self.index.values():
            index.db.close()
