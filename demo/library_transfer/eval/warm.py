"""Measure serial warm lookups for the same questions with balanced order and verify exact packet reproduction."""

import argparse
import json
import os
import platform
import random
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import median, quantiles

import study

from demo.library_transfer.reader import DenseEncoder, Engine


def summarize(values):
    return dict(
        n=len(values),
        p50=median(values),
        p95=quantiles(values, n=100, method="inclusive")[94],
        mean=sum(values) / len(values),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--stage", default="primary")
    cli.add_argument("--repetitions", type=int, default=8)
    cli.add_argument("--extra", type=Path)
    args = cli.parse_args()
    out = study.root_for(args.stage)
    design, packets = study.verify_seal(out)
    corpus = study.ROOT / design["fixture"] / "corpus"
    extra = study.read(args.extra) if args.extra else []
    arms = design["arms"]
    rng = random.Random(study.STUDY_SEED)
    rows, groups = [], defaultdict(list)
    start = datetime.now(UTC).isoformat()
    load_before = os.getloadavg()
    with tempfile.TemporaryDirectory(prefix="source-timing-") as folder:
        with DenseEncoder(cache_path=Path(folder) / "fresh.sqlite") as enc:
            build = time.perf_counter()
            engine = Engine(corpus, enc, extra_records=extra)
            build = time.perf_counter() - build
            build_embeddings = enc.inferred
            try:
                for arm in arms:
                    for qid in sorted(packets)[:2]:
                        engine.packet(packets[qid]["question"], arm, design["cap"])
                for rep in range(args.repetitions):
                    ids = sorted(packets)
                    rng.shuffle(ids)
                    # Rotate per question/repetition to counterbalance direct within-block position.
                    for i, qid in enumerate(ids):
                        shift = (i + rep) % len(arms)
                        order = arms[shift:] + arms[:shift]
                        if rep % 2:
                            order = list(reversed(order))
                        for j, arm in enumerate(order):
                            view = engine.packet(packets[qid]["question"], arm, design["cap"])
                            assert view["text"] == packets[qid][arm]["text"], (qid, arm)
                            row = dict(
                                repetition=rep + 1,
                                id=qid,
                                arm=arm,
                                order=j + 1,
                                retrievalMs=view["retrievalMs"],
                                queryEmbeddingMs=view["queryEmbeddingMs"],
                            )
                            rows.append(row)
                            groups[arm].append(row)
                assert enc.inferred - build_embeddings == len(rows) + len(arms) * 2
            finally:
                engine.close()
    result = dict(
        stage=args.stage,
        freezeSHA256=study.filehash(out / "freeze.json"),
        seed=study.STUDY_SEED,
        repetitions=args.repetitions,
        questions=len(packets),
        clock="time.perf_counter, milliseconds",
        startUTC=start,
        endUTC=datetime.now(UTC).isoformat(),
        buildSeconds=build,
        buildEmbeddings=build_embeddings,
        warmupQueries=2 * len(arms),
        warmupTreatment="Warm each arm with two queries before measurement.",
        queryCache="Off. Each lookup embeds the query, searches and renders source.",
        scope="One warm local index, serial requests, shared host with active trial processes.",
        os=platform.system(),
        machine=platform.machine(),
        logicalCPUs=os.cpu_count(),
        loadBefore=load_before,
        loadAfter=os.getloadavg(),
        metrics={
            arm: {k: summarize([r[k] for r in rs]) for k in ("retrievalMs", "queryEmbeddingMs")}
            for arm, rs in groups.items()
        },
        samples=rows,
    )
    dest = out / "warm-timings.json"
    if dest.exists():
        raise FileExistsError(dest)
    study.qc.save(dest, result)
    print(json.dumps(result["metrics"], indent=2))


if __name__ == "__main__":
    main()
