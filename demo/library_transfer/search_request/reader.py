"""Serve a short list of requested evidence needs against source-bound records under one reading allowance."""

import argparse
import itertools
import time
from pathlib import Path

import numpy as np

from demo.library_transfer.catalogue.bundles import BundleReader, validate
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid, tokens
from demo.library_transfer.rerank.packets import flat_groups


class RequestReader:
    def __init__(self, engine, records):
        self.e = engine
        self.bundle = BundleReader(engine, records)
        original = []
        for group in self.bundle.groups:
            doc = engine.atoms[group[0][0]].doc
            original.append(engine.label(doc) + "\n" + "\n".join(engine.atoms[k].text for part in group for k in part))
        self.original = Hybrid(original, engine.encoder)
        self.lookup = {(a.doc, a.line, a.a): i for i, a in enumerate(engine.atoms)}

    def group_keys(self, scores):
        e = self.e
        groups = []
        for j in np.argsort(-scores, kind="stable")[:35]:
            parts = self.bundle.groups[j]
            # Give separate original ranges attached to one record a first excerpt each.
            early = [p[:2] for p in parts]
            keys = list(dict.fromkeys(itertools.chain.from_iterable(early + parts)))
            hdrs = [e.dependencies[k] for k in keys if k in e.dependencies]
            groups.append(list(dict.fromkeys(hdrs + keys)))
        return groups

    def packet(self, question, slots):
        e = self.e
        if not slots:
            slots = [dict(search=question, need=question)]
        qs = list(dict.fromkeys([question, *[s[k] for s in slots for k in ("search", "need")]]))
        started = time.perf_counter()
        vs = dict(zip(qs, e.encoder.encode(qs, cache=False), strict=True))
        base = {q: e.flat_index.scores(q, v) for q, v in vs.items()}
        raw_order = np.argsort(-base[question], kind="stable")
        flat = []
        near = []
        for s in slots:
            score = 0.50 * base[s["search"]] + 0.32 * base[s["need"]] + 0.18 * base[question]
            rank = np.argsort(-score, kind="stable")[:50]
            flat.append(flat_groups(e, rank, False))
            near.append(flat_groups(e, rank, True))
        raw_ms = (time.perf_counter() - started) * 1000
        choices = {"planFlat": (flat, raw_ms), "planNearby": (near, raw_ms)}
        for arm, index in [("planSourceGroups", self.original), ("planNotes", self.bundle.index)]:
            start = time.perf_counter()
            scores = {q: index.scores(q, v) for q, v in vs.items()}
            groups = [
                self.group_keys(0.50 * scores[s["search"]] + 0.32 * scores[s["need"]] + 0.18 * scores[question])
                for s in slots
            ]
            choices[arm] = (groups, raw_ms + (time.perf_counter() - start) * 1000)
        views = {}
        for arm, (options, search_ms) in choices.items():
            t = time.perf_counter()
            slots_to_pack = []
            if len(slots) == 1:
                slots_to_pack.append(([e.flat[raw_order[0]].keys], 155))
            options_budget = (900 - 2 * (len(slots) + 1) - sum(b for _, b in slots_to_pack)) // len(slots)
            slots_to_pack.extend((groups, options_budget) for groups in options)
            seen = set()
            fragments = []
            sources = []
            for groups, cap in slots_to_pack:
                remaining = ([k for k in group if k not in seen] for group in groups)
                packed = e._pack(remaining, cap)
                if packed["text"]:
                    fragments.append(packed["text"])
                    sources.extend(packed["sources"])
                for v in packed["sources"]:
                    seen.add(self.lookup[v["document"], v["start_line"], v["start_char"]])
            text = "\n\n".join(fragments)
            assert tokens(text) <= 900
            views[arm] = dict(
                text=text,
                sources=sources,
                tokens=tokens(text),
                retrievalMs=search_ms + (time.perf_counter() - t) * 1000,
            )
        return views

    def close(self):
        self.original.db.close()
        self.bundle.index.db.close()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("fixture", "plans", "ingest", "cache", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--panel", required=True, choices=("u1", "u2", "primary", "unscoped"))
    a = c.parse_args()
    root = a.fixture / "corpus"
    validate(root, a.ingest)
    base_stage = {"u1": "u1-base", "u2": "u2-base", "primary": "primary", "unscoped": "unscoped"}[a.panel]
    geometry = {"u1": "U1", "u2": "U2", "primary": "Primary", "unscoped": "Authored-unscoped"}[a.panel]
    _, original = study.verify_seal(study.root_for(base_stage))
    programs = [Path(__file__), Path(__file__).with_name("plan.py"), Path(__file__).with_name("protocol.md")]
    a.out.mkdir(exist_ok=True, parents=True)
    study.write_once(
        a.out / "policy.json", {str(p): study.filehash(p) for p in programs + [a.plans, a.ingest / "records.json"]}
    )
    with DenseEncoder(a.cache) as enc:
        e = Engine(root, enc)
        reader = RequestReader(e, study.read(a.ingest / "records.json"))
        try:
            rows = []
            for q in study.read(a.plans):
                assert original[q["id"]]["question"] == q["question"]
                rows.append(dict(id=q["id"], question=q["question"], arms=reader.packet(q["question"], q["requests"])))
            study.write_once(a.out / "views.json", rows)
        finally:
            reader.close()
            e.close()
    assess = ProofCoverage(geometry)
    outcomes = []
    for q in rows:
        i = q["id"]
        views = {m: original[i][m] for m in ("flat", "nearby")} | q["arms"]
        outcomes.append({"id": i, "arms": {m: assess.score(i, v) for m, v in views.items()}})
    scores = {m: sum(r["arms"][m] is True for r in outcomes) for m in outcomes[0]["arms"]}
    study.write_once(a.out / "source-outcomes.json", dict(rows=outcomes, scores=scores))
    print(a.panel, scores, flush=True)


if __name__ == "__main__":
    main()
