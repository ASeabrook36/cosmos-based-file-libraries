"""Measure actual local storage and warm query, ranking and packing time for the production 500/5000 comparison."""

import json
import random
import sqlite3
import tempfile
from dataclasses import asdict
from functools import partial
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import production_window_native as trial
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from fli.chunking import Chunker


def run():
    dest = trial.POOLED / "local-costs.json"
    if dest.is_file():
        print(study.read(dest)["summary"])
        return
    rng = random.Random(12065500)
    measurements = []
    builds = []
    summaries = []
    repetitions = 4
    cache = Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")
    with DenseEncoder(cache) as encoder, tempfile.TemporaryDirectory(prefix="prod-window-disk-") as tmp:
        base = Path(tmp)
        for panel in trial.PANELS:
            out = trial.stage(panel)
            design, qs = study.verify_seal(out)
            corpus = study.ROOT / design["fixture"] / "corpus"
            original = study.read(trial.trial.OUT / panel / "protocol.json")["source"]
            dbs = {}
            try:
                for arm, width in zip(trial.ARMS, (500, 5000), strict=True):
                    folder = base / (panel + arm)
                    folder.mkdir()
                    start = perf_counter()
                    chunks = []
                    titles = {}
                    for name in original:
                        with patch.object(trial.engine, "Chunker", partial(Chunker, target=width, overlap=50)):
                            title, units, _, _ = trial.engine.locate_chunks(corpus / name, corpus)
                        titles[name] = title
                        chunks.extend(units)
                    located = perf_counter()
                    dbs[arm] = db = trial.engine.NativeIndex(chunks, titles, encoder)
                    db.hybrid.db.commit()
                    indexed = perf_counter()
                    disk = sqlite3.connect(folder / "lexical.sqlite")
                    try:
                        db.hybrid.db.backup(disk)
                    finally:
                        disk.close()
                    np.save(folder / "vectors.npy", db.hybrid.vectors, allow_pickle=False)
                    with (folder / "coordinates.jsonl").open("w") as output:
                        for chunk in chunks:
                            output.write(json.dumps(asdict(chunk), separators=(",", ":"), ensure_ascii=False) + "\n")
                    stored = {f.name: f.stat().st_size for f in folder.iterdir()}
                    builds.append(
                        dict(
                            panel=panel,
                            arm=arm,
                            chunks=len(chunks),
                            storageBytes=stored,
                            totalBytes=sum(stored.values()),
                            parseAndMapMs=1000 * (located - start),
                            indexMsWithVerifiedCachedDocVectors=1000 * (indexed - located),
                            persistMs=1000 * (perf_counter() - indexed),
                        )
                    )
                order = [(qid, arm) for qid in qs for arm in trial.ARMS]
                for _ in range(repetitions):
                    rng.shuffle(order)
                    for qid, arm in order:
                        q = qs[qid]
                        start = perf_counter()
                        vector = encoder.encode([q["question"]], cache=False)[0]
                        embedded = perf_counter()
                        view = dbs[arm].packet(q["question"], vector, neighbor=True, budget=trial.CAP)
                        finished = perf_counter()
                        assert view["text"] == q[arm]["text"] and view["tokens"] == q[arm]["tokens"]
                        measurements.append(
                            dict(
                                panel=panel,
                                arm=arm,
                                id=qid,
                                uncachedQueryEmbedMs=1000 * (embedded - start),
                                rankingAndPackingMs=1000 * (finished - embedded),
                                endToEndMs=1000 * (finished - start),
                            )
                        )
            finally:
                for db in dbs.values():
                    db.hybrid.db.close()
    for panel in ["all", *trial.PANELS]:
        for arm in trial.ARMS:
            rs = [z for z in measurements if z["arm"] == arm and (panel == "all" or z["panel"] == panel)]
            bs = [b for b in builds if b["arm"] == arm and (panel == "all" or b["panel"] == panel)]
            summaries.append(
                dict(
                    panel=panel,
                    arm=arm,
                    n=len(rs),
                    actualBytes=sum(b["totalBytes"] for b in bs),
                    units=sum(b["chunks"] for b in bs),
                    p50Ms=median(z["endToEndMs"] for z in rs),
                    p95Ms=float(np.quantile([z["endToEndMs"] for z in rs], 0.95)),
                    rankingAndPackingP50Ms=median(z["rankingAndPackingMs"] for z in rs),
                )
            )
    study.write_once(
        dest,
        dict(
            repetitions=repetitions,
            indexConstruction="Verified existing document-vector cache. "
            "FTS5, actual 384-dimension vectors and the complete replay coordinate projection persisted locally; each "
            "query embeds afresh. Shared host, one sequential randomized stream, Python and "
            "packing included, no native answering time and no network or Cosmos charges.",
            summary=summaries,
            builds=builds,
            measurements=measurements,
        ),
    )
    print(summaries)


if __name__ == "__main__":
    run()
