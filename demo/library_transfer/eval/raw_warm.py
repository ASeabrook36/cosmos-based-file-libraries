"""Counterbalance serial warm lookup time and count the float32 vectors each passage strategy would need."""

import argparse
import random
from collections import defaultdict
from statistics import mean, median, quantiles
from time import perf_counter

from demo.library_transfer.raw_controls import ARMS, RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.scoped.reader import ScopedLibrary

from . import study
from .raw_prepare import PANELS


def bench(panel, reference_packets=None):
    root = study.root_for("raw-" + panel)
    design, qs = study.verify_seal(root)
    if reference_packets is not None:
        for row in reference_packets:
            expected = qs[row["id"]]
            assert expected["question"] == row["question"]
            for arm, view in row["arms"].items():
                if arm in expected:
                    assert expected[arm]["text"] == view["text"] and expected[arm]["sources"] == view["sources"]
                expected[arm] = view
    f = study.ROOT / design["fixture"]
    arms = ("structure", *ARMS)
    scoped = None
    global_index = None
    readers = {}
    rng = random.Random(study.STUDY_SEED)
    rows = []
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as encoder:
        try:
            if panel == "external-b-scoped":
                scoped = ScopedLibrary(f / "corpus", encoder, study.read(f / "provenance.json").get("files", {}))
            else:
                global_index = Engine(f / "corpus", encoder)

            def route(question):
                if scoped:
                    s = scoped.resolver.resolve(question)
                    return s.document, s.query, scoped.get_engine(s.document)
                return None, question, global_index

            for q in qs.values():
                doc, _, e = route(q["question"])
                if doc not in readers:
                    readers[doc] = RawReader(e)
            vector_counts = defaultdict(int)
            for rr in readers.values():
                e = rr.engine
                vector_counts["structure"] += len(e.flat) + len(e.units) + len(e.sections) + len(e.docs)
                vector_counts["raw425"] += len(rr.wide)
                vector_counts["raw425_neighbor"] += len(rr.wide)
                vector_counts["raw_multiscale"] += len(rr.wide) + len(rr.fine)

            def lookup(qid, arm):
                start = perf_counter()
                doc, query, eng = route(qs[qid]["question"])
                view = eng.packet(query, "structure") if arm == "structure" else readers[doc].packet(query, arm)
                elapsed = (perf_counter() - start) * 1000
                assert view["text"] == qs[qid][arm]["text"] and view["sources"] == qs[qid][arm]["sources"]
                return elapsed

            for a in arms:
                for qid in sorted(qs)[:2]:
                    lookup(qid, a)
            before = encoder.inferred
            for rep in range(4):
                ids = sorted(qs)
                rng.shuffle(ids)
                for i, qid in enumerate(ids):
                    offset = (i + rep) % 4
                    order = arms[offset:] + arms[:offset]
                    if rep % 2:
                        order = order[::-1]
                    for pos, a in enumerate(order):
                        elapsed = lookup(qid, a)
                        rows.append(dict(id=qid, arm=a, rep=rep + 1, position=pos + 1, searchMs=elapsed))
            assert encoder.inferred - before == len(rows)
        finally:
            for rr in readers.values():
                rr.close()
            if scoped:
                scoped.close()
            if global_index:
                global_index.close()
    metrics = {}
    for a in arms:
        values = [r["searchMs"] for r in rows if r["arm"] == a]
        metrics[a] = dict(
            n=len(values),
            mean=round(mean(values), 2),
            p50=round(median(values), 2),
            p95=round(quantiles(values, n=100, method="inclusive")[94], 2),
            standaloneVectors=vector_counts[a],
            standaloneFloat32Bytes=vector_counts[a] * 384 * 4,
        )
    obj = dict(
        notes=(
            "Four warm counterbalanced serial lookups per ID and arm on a shared machine. Times include title "
            "resolution if applicable, query embedding, ranking and rendering. Standalone vector estimates "
            "exclude source text, ANN structures, lexical index and metadata. File-local estimates sum the "
            "active file indexes and exclude the unused global index."
        ),
        freezeSHA256=study.filehash(root / "freeze.json"),
        metrics=metrics,
        samples=rows,
    )
    study.write_once(root / "raw-warm.json", obj)
    print(panel, metrics, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panels", nargs="+", choices=PANELS)
    for panel in p.parse_args().panels:
        bench(panel)
