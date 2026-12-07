"""Retrieve a complete original-source bundle for each indexed search description."""

import argparse
import itertools
import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid, tokens


class BundleReader:
    def __init__(self, engine, rows):
        self.engine = engine
        blocks = defaultdict(list)
        for r in rows:
            blocks[r["card"]].append(r)
        self.groups = []
        texts = []
        by_line = defaultdict(list)
        for k, atom in enumerate(engine.atoms):
            by_line[atom.doc, atom.line].append(k)
        self.reverse = defaultdict(set)
        for i, members in enumerate(blocks.values()):
            first = members[0]
            doc = first["document"]
            description = first["text"]
            assert all(r["document"] == doc and r["text"] == description for r in members)
            spans = []
            for m in members:
                keys = [k for n in range(m["start_line"], m["end_line"] + 1) for k in by_line[doc, n]]
                if keys:
                    spans.append(keys)
                for k in keys:
                    self.reverse[k].add(i)
            self.groups.append(spans)
            texts.append(engine.label(doc) + "\n" + description)
        self.index = Hybrid(texts, engine.encoder)
        self.atom_units = defaultdict(list)
        for i, u in enumerate(engine.units):
            for k in u.keys:
                self.atom_units[k].append(i)

    def retrieve(self, q, policy, budget=900):
        e = self.engine
        start = time.perf_counter()
        vec = e.encoder.encode([q], cache=False)[0]
        embed = time.perf_counter()
        raw, flat = e._direct(q, vec)
        ranks = e._structured(q, vec, raw)
        unit_order = {idx: pos for pos, idx in enumerate(ranks)}
        cards = self.index.scores(q, vec)
        corroboration = np.zeros(len(cards))
        for i in flat[:20]:
            for k in e.flat[i].keys:
                for j in self.reverse[k]:
                    corroboration[j] = max(corroboration[j], raw[i])
        score = 0.78 * cards + 0.22 * corroboration
        ordered = np.argsort(-score, kind="stable")
        structured = []
        for i in ranks:
            keys = list(e.units[i].keys)
            headers = sorted({e.dependencies[k] for k in keys if k in e.dependencies})
            structured.append(headers + keys)
        bundles = []
        for i in ordered:
            groups = []
            for span in self.groups[i]:
                # Restrict an unusually long referenced range to the most relevant source units within it.
                keys = span
                if sum(tokens(e.atoms[k].text) + 1 for k in keys) > 225:
                    priority = sorted(
                        keys,
                        key=lambda k: (
                            min(unit_order[ix] for ix in self.atom_units[k]) if self.atom_units[k] else len(ranks)
                        ),
                    )
                    kept = set()
                    cost = 0
                    for k in priority:
                        n = tokens(e.atoms[k].text)
                        if cost + n > 225:
                            continue
                        kept.add(k)
                        cost += n
                    keys = [k for k in keys if k in kept]
                hdr = sorted({e.dependencies[k] for k in keys if k in e.dependencies})
                groups.append(hdr + keys)
            bundles.append(list(dict.fromkeys(itertools.chain.from_iterable(groups))))
            if len(bundles) == 36:
                break
        if policy == "bundle":
            candidates = bundles
        elif policy == "blend":
            candidates = [s for pair in zip(bundles, structured, strict=False) for s in pair]
        elif policy == "reserve":
            candidates = [structured[0], bundles[0], list(e.flat[flat[0]].keys)]
            candidates += list(itertools.chain.from_iterable(zip(bundles[1:], structured[1:], strict=False)))
        else:
            raise ValueError(policy)
        packed = e._pack(candidates, budget)
        return {
            **packed,
            "retrievalMs": 1000 * (time.perf_counter() - start),
            "queryEmbeddingMs": 1000 * (embed - start),
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("corpus", "ingest", "questions", "out"):
        p.add_argument("--" + arg, required=True, type=Path)
    p.add_argument("--budgets", nargs="+", type=int, default=[630, 900])
    p.add_argument(
        "--policies", nargs="+", choices=["bundle", "blend", "reserve"], default=["bundle", "blend", "reserve"]
    )
    a = p.parse_args()
    validate(a.corpus, a.ingest)
    rows = json.loads((a.ingest / "records.json").read_bytes())
    with DenseEncoder() as enc:
        e = Engine(a.corpus, enc)
        b = BundleReader(e, rows)
        try:
            results = []
            for q in json.loads(a.questions.read_bytes()):
                assert set(q) == {"id", "question"}
                views = {
                    f"{policy}{budget}": b.retrieve(q["question"], policy, budget)
                    for budget in a.budgets
                    for policy in a.policies
                }
                results.append({**q, "arms": views})
            a.out.write_text(json.dumps(results, indent=2) + "\n")
        finally:
            e.close()
            b.index.db.close()


if __name__ == "__main__":
    main()
