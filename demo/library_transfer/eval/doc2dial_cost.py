"""Time independently invoked, warmed local government retrieval at the shared 900-token allowance."""

import argparse
import random
from collections import defaultdict
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder


def call(lib, question, arm, cap, enc):
    ready = lib.reader
    started = perf_counter()
    key = "fixed500" if arm == "near500" else arm
    v = enc.encode([question], cache=False)[0]
    ranked = {}
    scores = {}
    clock = {}

    def rank(k):
        t = perf_counter()
        scores[k] = ready.indexes[k].scores(question, v)
        ranked[k] = np.argsort(-scores[k], kind="stable").tolist()
        clock[k] = 1000 * (perf_counter() - t)

    rank(key)

    # The frozen packet implementation consults this index only when it encounters an over-limit range.
    class Fine(dict):
        def __missing__(self, doc):
            if "fixed500" not in ranked:
                rank("fixed500")
            spans = ready.units["fixed500"]
            self[doc] = [spans[i] for i in ranked["fixed500"] if spans[i].doc == doc]
            return self[doc]

    got = ready.packet(arm, cap, ranked, scores, Fine(), clock)
    return got, (perf_counter() - started) * 1000


def run(reps):
    rng = random.Random(6172026)
    out = trial.OUT
    receipt = []
    for panel in ("A", "B"):
        dest = out / panel
        docs = {k: (dest / "corpus" / k).read_text() for k in study.read(dest / "files.json")}
        ref = {
            (z["id"], z["scope"], z["arm"]): z["ranges"]
            for z in trial.json.loads(trial.gzip.decompress((dest / "openings.json.gz").read_bytes()))
            if z["cap"] == 900
        }
        qs = study.read(dest / "gold.json")
        with DenseEncoder("/private/tmp/library-gov-section-transfer.sqlite") as e:
            indices = {"library": trial.Library(docs, e)}
            try:
                for q in qs:
                    doc = q["sourceDocument"]
                    indices[doc] = trial.Library({doc: docs[doc]}, e)
                for rep in range(reps):
                    jobs = [(q, scope, arm) for q in qs for scope in trial.SCOPES for arm in trial.ARMS]
                    rng.shuffle(jobs)
                    for q, scope, arm in jobs:
                        doc = q["sourceDocument"]
                        answer, ms = call(indices[doc if scope == "file" else "library"], q["question"], arm, 900, e)
                        assert answer["ranges"] == ref[q["id"], scope, arm]
                        receipt.append(dict(panel=panel, id=q["id"], scope=scope, arm=arm, repetition=rep, ms=ms))
            finally:
                for ix in indices.values():
                    ix.close()
    by = defaultdict(list)
    for r in receipt:
        by[r["scope"], r["arm"]].append(r["ms"])
    summary = [
        dict(scope=s, arm=a, n=len(ns), p50p95ms=np.quantile(ns, [0.5, 0.95]).tolist())
        for (s, a), ns in sorted(by.items())
    ]
    study.write_once(
        out / "local-query-cost.json",
        dict(
            repetitions=reps,
            cap=900,
            method="Shuffled single independent warm retrieval calls with a fresh query embedding each time. "
            "Original physical ranges must match the sealed opening. Includes local hybrid lookup and packing, "
            "shared host, no remote serving or answer model time. File-scoped indices are already warm in memory.",
            summary=summary,
            rows=receipt,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repetitions", type=int, default=3)
    run(p.parse_args().repetitions)
