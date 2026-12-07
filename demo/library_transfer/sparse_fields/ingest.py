"""Install source-only learned indexes and seal their byte files before loading a single question."""

import argparse
import hashlib
import shutil
import sqlite3
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.sparse_intake import trial

from .field import CACHE, HERE, MODEL, OUT, PANELS, Sources, SparseIndex, paths


def cache_path(panel):
    return CACHE / ("sparse-field-" + panel + ".sqlite")


def binary_root(panel):
    return CACHE / "sparse-field-indexes" / panel


def memo_present(cache, texts):
    key = hashlib.sha256(Path(trial.__file__).with_name("worker.py").read_bytes()).digest()
    with sqlite3.connect(cache) as db:
        return sum(
            db.execute("SELECT 1 FROM item WHERE k=?", (hashlib.sha256(key + s.encode()).digest(),)).fetchone()
            is not None
            for s in dict.fromkeys(texts)
        )


def collect(worker, kind, texts):
    return [row for i in range(0, len(texts), 18) for row in worker.run(kind, texts[i : i + 18])]


def freeze():
    code = [HERE / n for n in ("protocol.md", "field.py", "ingest.py", "retrieve.py")]
    code.extend([Path(trial.__file__), Path(trial.__file__).with_name("worker.py")])
    study.write_once(
        OUT / "freeze.json",
        dict(
            code={str(p.relative_to(study.ROOT)): study.filehash(p) for p in code},
            panels=PANELS,
            model=study.read(MODEL / "lock.json"),
            sourceInputs="Each panel compiler receives only its corpus directory.",
        ),
    )


def run(panel):
    out = OUT / panel
    out.mkdir(parents=True, exist_ok=True)
    freeze()
    cache = cache_path(panel)
    if not cache.exists():
        shutil.copyfile(CACHE / "sparse-memo.sqlite", cache)
    source = Sources(study.RECORDS / PANELS[panel] / "corpus")
    plain, context = trial.inputs(source)
    pathtexts, real, wrong = paths(source)
    bind = dict(source.digests)
    study.write_once(out / "source-lock.json", dict(documents=bind, freeze=study.filehash(OUT / "freeze.json")))
    binary = binary_root(panel)
    binary.mkdir(exist_ok=True, parents=True)
    worker = trial.Worker(MODEL, cache)
    types = {}
    t = perf_counter()
    try:
        # Force model load out of the document timings.
        worker.run("query", ["index initialization"])
        load_s = perf_counter() - t
        for name, texts in [("plain", plain), ("paths", pathtexts), ("concat", context)]:
            start = perf_counter()
            unique = list(dict.fromkeys(texts))
            hits = memo_present(cache, unique)
            selected = [s for s in unique if s]
            raw = collect(worker, "document", selected)
            idx = dict(zip(selected, raw, strict=True))
            idx[""] = [[], []]
            rows = [idx[s] for s in texts]
            elapsed = perf_counter() - start
            lexical = collect(worker, "query", unique)
            tokenized = {s: set(v[0]) for s, v in zip(unique, lexical, strict=True)}
            index = SparseIndex.encode(rows)
            file = binary / (name + ".npz")
            index.write(file)
            totals = [len(row[0]) for row in rows]
            unseen = sum(len(set(row[0]) - tokenized[s]) for s, row in zip(texts, rows, strict=True))
            types[name] = dict(
                rows=len(rows),
                uniqueInputs=len(unique),
                cacheHits=hits,
                newInputs=len(unique) - hits - (1 if "" in unique else 0),
                buildSeconds=elapsed,
                vocabulary=len(index.terms),
                postings=sum(totals),
                meanTerms=float(np.mean(totals)),
                novelPostings=unseen,
                indexBytes=file.stat().st_size,
                sha256=study.filehash(file),
            )
            if name == "paths":
                literal = SparseIndex.encode([(list(sorted(tokenized[s])), [1.0] * len(tokenized[s])) for s in texts])
                literal.write(binary / "literal.npz")
            print(panel, name, "rows", len(rows), "seconds", round(elapsed, 2), "memo hits", hits, flush=True)
    finally:
        worker.close()
    parts = {"real": real.tolist(), "wrong": wrong.tolist(), "texts": pathtexts}
    study.write_once(out / "membership.json", parts)
    stats = dict(
        fields=types,
        sourceFiles=len(bind),
        modelLoadSeconds=load_s,
        withPath=int(np.count_nonzero(real)),
        changedByDisplacement=int(np.count_nonzero(real != wrong)),
        membershipBytes=real.nbytes,
        fieldHashes={f.name: study.filehash(f) for f in sorted(binary.glob("*.npz"))},
        membershipHash=study.filehash(out / "membership.json"),
    )
    if not (out / "installation.json").exists():
        study.qc.save(out / "installation.json", stats)
    else:
        assert study.read(out / "installation.json")["fieldHashes"] == stats["fieldHashes"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    run(p.parse_args().panel)
