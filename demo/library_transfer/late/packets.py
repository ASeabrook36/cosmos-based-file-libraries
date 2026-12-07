"""Compare the same token-level relevance model over standard windows and original structural units."""

import argparse
import itertools
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np

from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.rerank.packets import flat_groups, structure_groups


class Index:
    def __init__(self, e):
        self.e = e
        python = os.getenv(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        folder = os.getenv("library_COLBERT_DIR", "/private/tmp/library-public-bench")
        self.worker = subprocess.Popen(
            [python, str(Path(__file__).with_name("worker.py")), folder],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        raw = [("", e.label(u.doc) + "\n" + u.text) for u in e.flat]
        full = [("", e._unit_text(u)) for u in e.units]
        contextual = []
        for u in e.units:
            first = u.keys[0]
            previous = (
                e.atoms[first - 1].text[-250:]
                if first > e.by_doc[u.doc][0] and e.atoms[first - 1].section == u.section
                else ""
            )
            ctx = [e.atoms[e.dependencies[k]].text for k in u.keys if k in e.dependencies]
            contextual.append((" / ".join([e.titles[u.doc], *u.path[-2:], *dict.fromkeys(ctx), previous]), u.text))
        self.stats = {
            key: self.call({"index": key, "records": recs})
            for key, recs in [("raw", raw), ("full", full), ("contextual", contextual)]
        }

    def call(self, payload):
        self.worker.stdin.write(json.dumps(payload) + "\n")
        self.worker.stdin.flush()
        response = self.worker.stdout.readline()
        if not response:
            raise RuntimeError("Local ColBERT worker exited")
        return json.loads(response)

    def rank(self, question, key, shortlist):
        # Keep the best first-stage results reachable and independently rank using a late similarity score.
        n = min(80, len(shortlist))
        candidates = list(map(int, shortlist[:n]))
        scores = np.asarray(self.call({"index": key, "query": question, "candidates": candidates}))
        order = np.argsort(-scores, kind="stable")
        rr = 0.28 / (12 + np.arange(n))
        rr[order] += 0.72 / (12 + np.arange(n))
        return [candidates[i] for i in np.argsort(-rr, kind="stable")]

    def packets(self, question, budget):
        e = self.e
        start = time.perf_counter()
        vec = e.encoder.encode([question], cache=False)[0]
        raw, flat = e._direct(question, vec)
        structure = e._structured(question, vec, raw)
        shortlist_ms = (time.perf_counter() - start) * 1000
        scores = {}
        work = {}
        for key, order in [("raw", flat), ("full", structure), ("contextual", structure)]:
            t = time.perf_counter()
            work[key] = self.rank(question, key, order)
            scores[key] = (time.perf_counter() - t) * 1000
        fg = flat_groups(e, work["raw"], False)
        ng = flat_groups(e, work["raw"], True)
        full = structure_groups(e, work["full"])
        context = structure_groups(e, work["contextual"])
        mixed = fg[:1] + list(itertools.chain.from_iterable(zip(context, fg[1:], strict=False))) + fg[1:]
        views = {}
        for arm, groups, keys in [
            ("colflat", fg, ["raw"]),
            ("colnearby", ng, ["raw"]),
            ("colstructure", full, ["full"]),
            ("colcontext", context, ["contextual"]),
            ("colmixed", mixed, ["raw", "contextual"]),
        ]:
            t = time.perf_counter()
            packet = e._pack(groups, budget)
            views[arm] = {
                **packet,
                "retrievalMs": shortlist_ms + sum(scores[k] for k in keys) + (time.perf_counter() - t) * 1000,
            }
        return views

    def close(self):
        self.worker.stdin.close()
        self.worker.wait(timeout=15)
        self.worker.stdout.close()


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("corpus", "questions", "out", "stats"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--budget", type=int, default=900)
    a = c.parse_args()
    with DenseEncoder() as enc:
        e = Engine(a.corpus, enc)
        late = Index(e)
        try:
            qs = json.loads(a.questions.read_bytes())
            if any(set(q) != {"id", "question"} for q in qs):
                raise ValueError("Only neutral questions")
            result = [{**q, "arms": late.packets(q["question"], a.budget)} for q in qs]
            a.out.write_text(json.dumps(result, indent=2) + "\n")
            a.stats.write_text(json.dumps(late.stats, indent=2) + "\n")
        finally:
            late.close()
            e.close()


if __name__ == "__main__":
    main()
