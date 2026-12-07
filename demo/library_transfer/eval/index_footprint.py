"""Measure actual local FTS5 and vector footprint, with two cold embedding rebuilds from sealed index inputs."""

import argparse
import hashlib
import random
from statistics import mean
from time import perf_counter

import numpy as np

from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid

from . import study

INDEXES = {
    "flat190": ["flat"],
    "raw425": ["wide"],
    "raw_multiscale": ["fine", "wide"],
    "structure": ["flat", "unit", "section", "document"],
    "raw_multiscale_plus_structure": ["fine", "wide", "flat", "unit", "section", "document"],
}


def footprint(hybrid):
    db = hybrid.db
    db.commit()
    size = db.execute("PRAGMA page_size").fetchone()[0] * db.execute("PRAGMA page_count").fetchone()[0]
    text = [r[0] for r in db.execute("SELECT body FROM item ORDER BY rowid")]
    assert len(text) == len(hybrid.vectors)
    return {
        "vectors": len(text),
        "float32VectorBytes": hybrid.vectors.nbytes,
        "sqliteFTS5DatabaseBytes": size,
        "indexedTextUtf8Bytes": sum(len(t.encode()) for t in text),
        "combinedFTS5AndVectorBytes": hybrid.vectors.nbytes + size,
    }, text


class Meter:
    def __init__(self, encoder):
        self.encoder = encoder
        self.seconds = 0

    def encode(self, texts):
        start = perf_counter()
        output = self.encoder.encode(texts)
        self.seconds += perf_counter() - start
        return output


def rebuild(indexes, texts, references):
    with DenseEncoder() as enc:
        enc.encode(["Local benchmark initialization, outside the measurement."], cache=False)
        assert enc.inferred == 1
        mt = Meter(enc)
        start = perf_counter()
        copies = []
        for name in indexes:
            hybrid = Hybrid(texts[name], mt)
            hybrid.db.commit()
            copies.append(hybrid)
        total = perf_counter() - start
        for name, hybrid in zip(indexes, copies, strict=True):
            similarity = np.einsum("ij,ij->i", hybrid.vectors, references[name].vectors)
            assert float(min(similarity)) > 0.99999
            assert footprint(hybrid)[1] == texts[name]
            hybrid.db.close()
        return {
            "hybridBuildSeconds": total,
            "embeddingAndCacheSeconds": mt.seconds,
            "inferredTexts": enc.inferred - 1,
            "inMemoryEmbeddingCacheHits": enc.warm_hits,
        }


def run(panel, timed):
    base = study.root_for(panel)
    d, _ = study.verify_seal(base)
    corpus = study.ROOT / d["fixture"] / "corpus"
    source_files = [f for f in corpus.rglob("*") if f.is_file()]
    inputs = {}
    totals = {}
    times = {}
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        e = Engine(corpus, enc)
        raw = RawReader(e)
        try:
            indexes = dict(
                flat=e.flat_index,
                unit=e.unit_index,
                section=e.sec_index,
                document=e.doc_index,
                wide=raw.wide_index,
                fine=raw.fine_index,
            )
            for name, index in indexes.items():
                totals[name], inputs[name] = footprint(index)
            by_arm = {
                a: {k: sum(totals[n][k] for n in indexes_used) for k in totals["flat"]}
                for a, indexes_used in INDEXES.items()
            }
            if timed:
                arms = [a for a in INDEXES if a != "raw_multiscale_plus_structure"]
                random.Random(20261206).shuffle(arms)
                for rep, order in enumerate((arms, list(reversed(arms))), 1):
                    for a in order:
                        print("Rebuilding", panel, rep, a, flush=True)
                        times.setdefault(a, []).append(rebuild(INDEXES[a], inputs, indexes))
            return {
                "panel": panel,
                "files": len(source_files),
                "sourceBytes": sum(f.stat().st_size for f in source_files),
                "inputsSHA256": {
                    k: hashlib.sha256(b"".join(len(t.encode()).to_bytes(8, "big") + t.encode() for t in v)).hexdigest()
                    for k, v in inputs.items()
                },
                "perIndex": totals,
                "standalone": by_arm,
                "coldBuildTrials": times,
                "meanHybridBuildSeconds": {
                    a: round(mean(v["hybridBuildSeconds"] for v in observations), 3)
                    for a, observations in times.items()
                },
                "notes": (
                    "Counts actual local float32 matrices and committed standalone SQLite FTS5 database pages, "
                    "including FTS stored text. Excludes source storage, locator metadata, graph adjacency, "
                    "ANN, database service overhead, cache and model weights. The composed mode stores the union "
                    "of the six frozen indexes. Timed trials rebuild from the exact source-index strings with a "
                    "fresh in-memory embedding cache per strategy. They exclude parsing, model startup, warming "
                    "one neutral query and ANN deployment. Two reversed-order repetitions on a shared machine. "
                    "All recomputed text arrays must match exactly and cosine agreement with sealed-model "
                    "embeddings must exceed 0.99999 per row. These are CPU and local bytes, not Cosmos RU or pricing."
                ),
            }
        finally:
            raw.close()
            e.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "unscoped", "scale"))
    p.add_argument("--timed", action="store_true")
    a = p.parse_args()
    result = run(a.panel, a.timed)
    path = study.RECORDS / ("reader-index-footprint-" + a.panel + ".json")
    study.write_once(path, result)
    print(path, flush=True)
