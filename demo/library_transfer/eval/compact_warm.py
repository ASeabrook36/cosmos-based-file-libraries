"""Time all seven frozen conditions under counterbalanced serial lookups with one local model and no query cache."""

import argparse
import os
import random
from collections import defaultdict
from statistics import mean, median, quantiles

from demo.library_transfer.allocator import CompactReader
from demo.library_transfer.reader import DenseEncoder, Engine

from . import study


def run(panel):
    base = study.root_for("compact-" + panel)
    matched = study.root_for("compact-" + panel + "-matched")
    design, full = study.verify_seal(base)
    _, fixed = study.verify_seal(matched)
    fixture = study.ROOT / design["fixture"]
    arms = ["flat", "nearby", "structure", "compact", "flat_matched", "nearby_matched", "structure_matched"]
    rng = random.Random(study.STUDY_SEED)
    values = defaultdict(list)
    n = 4
    load = os.getloadavg()
    with DenseEncoder("/private/tmp/fli-ingest-confirmation-vecs.sqlite") as encoder:
        engine = Engine(fixture / "corpus", encoder)
        try:
            reader = CompactReader(engine)

            def lookup(qid, arm):
                q = full[qid]
                return (
                    reader.packet(q["question"])
                    if arm == "compact"
                    else engine.packet(
                        q["question"],
                        arm.removesuffix("_matched"),
                        max(q["compact"]["tokens"], 48) if arm.endswith("_matched") else 900,
                    )
                )

            for arm in arms:
                for qid in sorted(full)[:2]:
                    lookup(qid, arm)
            start = encoder.inferred
            rows = []
            for rep in range(n):
                ids = sorted(full)
                rng.shuffle(ids)
                for i, qid in enumerate(ids):
                    offset = (i + rep) % len(arms)
                    order = arms[offset:] + arms[:offset]
                    if rep % 2:
                        order.reverse()
                    for j, a in enumerate(order):
                        v = lookup(qid, a)
                        expected = full[qid].get(a, fixed[qid].get(a))
                        assert v["text"] == expected["text"] and v["sources"] == expected["sources"]
                        rows.append(
                            dict(
                                id=qid,
                                arm=a,
                                rep=rep + 1,
                                position=j + 1,
                                retrievalMs=v["retrievalMs"],
                                queryEmbeddingMs=v["queryEmbeddingMs"],
                            )
                        )
                        values[a].append(v["retrievalMs"])
            assert encoder.inferred - start == len(rows)
        finally:
            engine.close()
    summary = {
        a: dict(
            n=len(ms),
            p50=round(median(ms), 2),
            p95=round(quantiles(ms, n=100, method="inclusive")[94], 2),
            mean=round(mean(ms), 2),
        )
        for a, ms in values.items()
    }
    study.write_once(
        base / "compact-warm.json",
        dict(
            scope=(
                "Warm shared host, serial queries; four counterbalanced passes, no query caching, "
                "exact source packet matched each time."
            ),
            loadBefore=load,
            loadAfter=os.getloadavg(),
            metrics=summary,
            samples=rows,
        ),
    )
    print(panel, summary, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panels", nargs="+", choices=("primary", "external-a"))
    for panel in p.parse_args().panels:
        run(panel)
