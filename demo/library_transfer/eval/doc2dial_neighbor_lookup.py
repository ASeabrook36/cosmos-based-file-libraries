"""Measure independent warm searches for the six frozen government reader configurations."""

import random
from collections import defaultdict
from statistics import mean
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import doc2dial_sections as sections
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy.reader import Library
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid


def call(base, question, arm, encoder):
    start = perf_counter()
    vec = encoder.encode([question], cache=False)[0]
    key = {"near125": "fixed125", "near190": "fixed190"}.get(arm, arm)
    ranks, scores, times = {}, {}, {}

    def rank(k):
        t = perf_counter()
        scores[k] = base.indexes[k].scores(question, vec)
        ranks[k] = np.argsort(-scores[k], kind="stable").tolist()
        times[k] = 1000 * (perf_counter() - t)

    rank(key)

    class Fine(dict):
        def __missing__(self, doc):
            if "fixed500" not in ranks:
                rank("fixed500")
            spans = base.units["fixed500"]
            self[doc] = [spans[i] for i in ranks["fixed500"] if spans[i].doc == doc]
            return self[doc]

    working = Library.__new__(Library)
    working.docs = base.docs
    working.units = {**base.units, "fine190": base.units[key]}
    if arm.startswith("near"):
        for values in (ranks, scores, times):
            values["fine190"] = values[key]
        surface_arm = "near190"
    else:
        surface_arm = arm
    view = working.packet(surface_arm, 300, ranks, scores, Fine(), times)
    return view, (perf_counter() - start) * 1000


def run():
    result = []
    rng = random.Random(228604)
    repeats = 4
    seals = {}
    for label, stage in trial.STAGES.items():
        sealed, packets = study.verify_seal(stage)
        seals[label] = study.filehash(stage / "freeze.json")
        assert sealed["arms"] == trial.ARMS
        for panel in ("A", "B"):
            source = trial.SOURCES[label] / panel
            docs = {k: (source / "corpus" / k).read_text() for k in study.read(source / "files.json")}
            qids = study.read(source / "gold.json")
            with DenseEncoder("/private/tmp/library-gov-section-transfer.sqlite") as encoder:
                library = sections.Library(docs, encoder)
                index = library.reader
                try:
                    for width in (125, 190):
                        k = f"fixed{width}"
                        spans = [s for d in index.docs.values() for s in d.windows(d.root, width)]
                        index.units[k] = spans
                        index.indexes[k] = Hybrid([s.doc + "\n" + docs[s.doc][s.lo : s.hi] for s in spans], encoder)
                    for rep in range(repeats):
                        jobs = [(q["id"], a) for q in qids for a in trial.ARMS]
                        rng.shuffle(jobs)
                        for qid, arm in jobs:
                            frozen = packets[qid]
                            view, ms = call(index, frozen["question"], arm, encoder)
                            assert frozen[arm]["ranges"] == view["ranges"]
                            assert frozen[arm]["tokens"] == view["tokens"] <= 300
                            result.append(dict(study=label, panel=panel, id=qid, arm=arm, ms=ms, repetition=rep))
                finally:
                    library.close()
    grouped = defaultdict(list)
    for row in result:
        for group in (row["study"], row["study"] + "-" + row["panel"], "all"):
            grouped[group, row["arm"]].append(row["ms"])
    summary = [
        dict(cohort=s, arm=a, n=len(v), meanMs=mean(v), p50p95Ms=np.quantile(v, [0.5, 0.95]).tolist())
        for (s, a), v in sorted(grouped.items())
    ]
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "query-cost.json",
        dict(
            repeats=repeats,
            cap=300,
            scope="library",
            freezes=seals,
            method="Four shuffled independent calls per question/arm, in-memory corpus indexes and fresh query "
            "embedding each time. Time includes ranking, optional crop-helper lookup and evidence packing. Every "
            "original range and token count matched its native experiment packet. Shared host, no cloud service.",
            summary=summary,
            rows=result,
        ),
    )
    for row in summary:
        if row["cohort"] == "all":
            print(row, flush=True)


if __name__ == "__main__":
    run()
