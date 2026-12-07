"""Allocate original source evidence across the separate reports in a model's search request."""

import argparse
import itertools
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

from demo.library_transfer.news.reader import DATE, MONTH, NewsReader, rrf
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid


class Requests:
    def __init__(self, base):
        self.base = base
        self.e = base.e
        e = self.e
        self.keys = [k for k, a in enumerate(e.atoms) if a.line > 2]
        self.local = Hybrid([e.titles[e.atoms[k].doc] + "\n" + e.atoms[k].text for k in self.keys], e.encoder)
        self.docs = defaultdict(list)
        for i, u in enumerate(e.flat):
            self.docs[u.doc].append(i)
        self.body = defaultdict(list)
        for i, k in enumerate(self.keys):
            self.body[e.atoms[k].doc].append(i)

    def slots(self, q, plan):
        items = plan or [{"topic": q, "outlet": "", "publication_date": ""}]
        topics = [s["topic"] for s in items]
        seq = list(dict.fromkeys([q, *topics]))
        en = self.e.encoder.encode(seq, cache=False)
        flat = {t: rrf(self.base.index.scores(t, v)) for t, v in zip(seq, en, strict=True)}
        atom = {t: rrf(self.local.scores(t, v)) for t, v in zip(seq, en, strict=True)}
        date_values = set(re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", q))
        for m in DATE.finditer(q):
            try:
                date_values.add(date(int(m[3]), MONTH[m[1].lower()], int(m[2])).isoformat())
            except ValueError:
                continue
        result = []
        for s in items:
            t = s["topic"]
            score = 0.78 * flat[t] + 0.22 * flat[q]
            passages = np.argsort(-score, kind="stable")
            allowed = (
                {d for d, p in self.base.fields.sources.items() if p == s["outlet"]} if s["outlet"] else set(self.docs)
            )
            days = {d for d in allowed if self.base.fields.dates[d] == s["publication_date"]}
            # Accept only calendar dates actually present in the original request.
            if days and s["publication_date"] in date_values:
                allowed = days
            result.append(
                dict(
                    allowed=allowed or set(self.docs),
                    passages=passages,
                    passageScore=score,
                    atoms=0.82 * atom[t] + 0.18 * atom[q],
                )
            )
        return result

    def assemble(self, slots, scoped, shape, q):
        e = self.e
        options = []
        orders = []
        for slot in slots:
            ranked = [i for i in slot["passages"] if not scoped or e.flat[i].doc in slot["allowed"]]
            orders.append(ranked)
            seen = {}
            for i in ranked:
                doc = e.flat[i].doc
                if doc not in seen:
                    seen[doc] = float(slot["passageScore"][i])
                if len(seen) >= 7:
                    break
            options.append(list(seen.items()))

        def objective(combo):
            return sum(score for _, score in combo) + 0.018 * len({doc for doc, _ in combo})

        selected = [doc for doc, _ in max(itertools.product(*options), key=objective)]
        if shape in ("flat", "near"):
            # Match the same planned topics and baseline return operation in both conditions.
            ranked = []
            for doc, order in zip(selected, orders, strict=True):
                ranked.append([i for i in order if e.flat[i].doc == doc][:4] + order[:4])
            seq = list(dict.fromkeys(i for wave in itertools.zip_longest(*ranked) for i in wave if i is not None))
            groups = self.base.groups(seq, shape, q)
        else:
            spans = []
            for doc, slot in zip(selected, slots, strict=True):
                ids = self.body[doc]
                ordered = sorted(ids, key=lambda i: -slot["atoms"][i])
                spans.append([self.keys[i] for i in ordered])
            groups = []
            for j, wave in enumerate(itertools.zip_longest(*spans)):
                for i, k in enumerate(wave):
                    if k is None:
                        continue
                    doc = selected[i]
                    a = e.atoms[k]
                    groups.append(self.base.headers[doc])
                    group = [k]
                    if j == 0:
                        # Keep contiguous pieces of one original sentence independently of the encoder's input slices.
                        ids = e.by_doc[doc]
                        group = [
                            n for n in range(max(ids[0], k - 3), min(ids[-1], k + 3) + 1) if e.atoms[n].line == a.line
                        ]
                    groups.append(group)
                if j >= 15:
                    break
        return e._pack(groups, 900), selected

    def packet(self, q, plan):
        slots = self.slots(q, plan)
        output = {}
        audit = {}
        for scoped in (False, True):
            for shape in ("flat", "near", "sentences"):
                arm = ("typed" if scoped else "planned") + shape.title()
                output[arm], audit[arm] = self.assemble(slots, scoped, shape, q)
        return output, audit


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "queries", "plans", "cache", "out", "stats"):
        p.add_argument("--" + n, type=Path, required=True)
    a = p.parse_args()
    plan = {s["id"]: s for s in json.loads(a.plans.read_bytes())}
    with DenseEncoder(a.cache) as en:
        e = Engine(a.fixture / "corpus", en)
        base = NewsReader(e, json.loads((a.fixture / "provenance.json").read_bytes())["files"])
        reader = Requests(base)
        try:
            rows = []
            audit = []
            for q in json.loads(a.queries.read_bytes()):
                assert set(q) == {"id", "question"}
                v, s = reader.packet(q["question"], plan[q["id"]]["steps"])
                rows.append({**q, "arms": v})
                audit.append(dict(id=q["id"], choices=s))
            a.out.write_text(json.dumps(rows, indent=2) + "\n")
            a.stats.write_text(json.dumps(audit, indent=2) + "\n")
        finally:
            reader.local.db.close()
            base.close()
            e.close()


if __name__ == "__main__":
    main()
