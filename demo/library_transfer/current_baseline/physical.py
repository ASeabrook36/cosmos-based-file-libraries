"""Materialize actual local FTS and vector indexes and time loading, embedding, retrieval and packing."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import time
from dataclasses import asdict
from functools import partial
from pathlib import Path
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid
from demo.library_transfer.scoped.reader import Resolver
from fli.chunking import Chunker

from . import engine
from .sizes import OUT, REGISTRY

STORAGE = Path("/private/tmp/library-public-bench/current-v1-materialized")
PANELS = ("u1", "u2", "scope-b", "scope-c", "primary", "unscoped")


def ms(start):
    return (time.perf_counter() - start) * 1000


def scope_id(doc):
    return hashlib.sha256(doc.encode()).hexdigest()[:16] if doc else "library"


def paths(panel, size):
    return STORAGE / panel / str(size), OUT / panel / f"physical-{size}.json", OUT / panel / f"timing-{size}.json"


def build(panel, size, vector_cache=None):
    stage, manifest, _ = paths(panel, size)
    if manifest.exists():
        for f in study.read(manifest)["files"]:
            p = stage / f["name"]
            assert p.stat().st_size == f["bytes"] and study.filehash(p) == f["sha256"]
        return
    stage.mkdir(exist_ok=True, parents=True)
    _, base = REGISTRY[panel]
    design, seed = study.verify_seal(study.root_for(base))
    corpus = study.ROOT / design["fixture"] / "corpus"
    start = time.perf_counter()
    titles = {}
    docs = {}
    source_bytes = 0
    for p in sorted(corpus.rglob("*.md")):
        doc = p.relative_to(corpus).as_posix()
        source_bytes += p.stat().st_size
        with patch.object(engine, "Chunker", partial(Chunker, target=size, overlap=30 if size == 190 else 50)):
            titles[doc], docs[doc], _, _ = engine.locate_chunks(p, corpus)
    parsed = ms(start)
    expected = study.read(OUT / panel / "chunk-digests.json")["v" + str(size)]
    assert expected == {doc: [hashlib.sha256(z.text.encode()).hexdigest() for z in zs] for doc, zs in docs.items()}
    scoped = panel.startswith("scope-")
    resolver = Resolver(titles, study.read(corpus.parent / "provenance.json")["files"] if scoped else {})
    scopes = (
        {scope_id(doc): items for doc, items in docs.items()}
        if scoped
        else {"library": [z for items in docs.values() for z in items]}
    )
    query_cases = {}
    for qid, row in seed.items():
        q = row["question"]
        resolution = resolver.resolve(q) if scoped else None
        query_cases[qid] = dict(
            query=resolution.query if resolution else q, scope=scope_id(resolution.document if resolution else None)
        )
    (stage / "queries.json").write_text(json.dumps(query_cases, ensure_ascii=False))
    # An empty process-local embedding cache forces true inference on every distinct native index string.
    build_started = time.perf_counter()
    with DenseEncoder(vector_cache) as encoder:
        for key, items in scopes.items():
            d = stage / key
            d.mkdir(exist_ok=True)
            idx = engine.NativeIndex(items, titles, encoder)
            # SQLite backup must see a completed write transaction on the source connection.
            idx.hybrid.db.commit()
            with sqlite3.connect(d / "lexical.sqlite") as dest:
                idx.hybrid.db.backup(dest)
            np.save(d / "vectors.npy", idx.hybrid.vectors, allow_pickle=False)
            idx.hybrid.db.close()
            with (d / "projection.jsonl").open("w") as f:
                for chunk in items:
                    f.write(json.dumps(asdict(chunk), separators=(",", ":"), ensure_ascii=False) + "\n")
        inferred = encoder.inferred
        embedding_seconds = encoder.elapsed
    build_time = ms(build_started)
    files = []
    for p in sorted(stage.glob("*/*")):
        stat = p.stat()
        files.append(
            dict(
                name=p.relative_to(stage).as_posix(),
                bytes=stat.st_size,
                allocatedBytes=stat.st_blocks * 512,
                sha256=study.filehash(p),
            )
        )
    assert not any(z["name"].endswith(("-wal", "-shm")) for z in files)
    report = dict(
        panel=panel,
        target=size,
        scopeCount=len(scopes),
        nativeChunkCount=sum(map(len, docs.values())),
        distinctVectorInferences=inferred,
        originalSourceBytes=source_bytes,
        parsedAndMappedMs=parsed,
        buildAndPersistMs=build_time,
        coldEmbeddingSeconds=embedding_seconds,
        reusedVerifiedVectorCache=bool(vector_cache),
        files=files,
        queryDescriptionsSHA256=study.filehash(stage / "queries.json"),
        sourceManifest=study.filehash(OUT / "lock.json"),
    )
    study.write_once(manifest, report)
    print("Materialized", panel, size, report["nativeChunkCount"], sum(f["bytes"] for f in files), flush=True)


def load(folder):
    idx = engine.NativeIndex.__new__(engine.NativeIndex)
    idx.hybrid = Hybrid.__new__(Hybrid)
    idx.hybrid.db = sqlite3.connect(f"file:{folder / 'lexical.sqlite'}?mode=ro", uri=True)
    idx.hybrid.vectors = np.load(folder / "vectors.npy", allow_pickle=False, mmap_mode="r")
    with (folder / "projection.jsonl").open() as f:
        idx.chunks = []
        for line in f:
            z = json.loads(line)
            z["pieces"] = [engine.Piece(**p) for p in z["pieces"]]
            idx.chunks.append(engine.NativeChunk(**z))
    return idx


def probe(panel, size, ids, repetitions):
    stage, manifest, _ = paths(panel, size)
    queries = study.read(stage / "queries.json")
    assert study.filehash(stage / "queries.json") == study.read(manifest)["queryDescriptionsSHA256"]
    expected = {z["id"]: z["arms"]["v" + str(size) + "Nearby"] for z in study.read(OUT / panel / "packets.json")}
    indexes = {}
    rows = []
    with DenseEncoder() as encoder:
        for repeat in range(repetitions):
            for qid in ids:
                q = queries[qid]
                start = time.perf_counter()
                if q["scope"] not in indexes:
                    indexes[q["scope"]] = load(stage / q["scope"])
                loaded = time.perf_counter()
                vec = encoder.encode([q["query"]], cache=False)[0]
                embedded = time.perf_counter()
                packet = indexes[q["scope"]].packet(q["query"], vec, neighbor=True)
                finished = time.perf_counter()
                saved = expected[qid]
                assert all(packet[k] == saved[k] for k in ("text", "sources", "tokens", "chunks"))
                rows.append(
                    dict(
                        id=qid,
                        passIndex=repeat,
                        loadMs=(loaded - start) * 1000,
                        queryEmbeddingMs=(embedded - loaded) * 1000,
                        rankAndPackMs=(finished - embedded) * 1000,
                        totalMs=(finished - start) * 1000,
                    )
                )
    for idx in indexes.values():
        idx.hybrid.db.close()
    return rows


def measure(panel, size):
    stage, _, timing = paths(panel, size)
    if timing.exists():
        return
    ids = sorted(
        study.read(stage / "queries.json"), key=lambda q: hashlib.sha256(("native-timing/" + q).encode()).hexdigest()
    )
    cold = []
    for q in ids[:3]:
        start = time.perf_counter()
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "demo.library_transfer.current_baseline.physical",
                "probe",
                panel,
                str(size),
                "--id",
                q,
            ],
            cwd=study.ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        elapsed = ms(start)
        row = json.loads(proc.stdout.strip().splitlines()[-1])[0]
        cold.append({**row, "freshPythonProcessWallMs": elapsed})
    warm = probe(panel, size, ids, 3)
    study.write_once(
        timing,
        dict(
            panel=panel,
            target=size,
            freshProcess=cold,
            allPasses=warm,
            warm=[r for r in warm if r["passIndex"] > 0],
            detail=(
                "Fresh session and empty query-model cache. The OS cache remained unmanaged. "
                "Every returned packet matched the sealed evidence."
            ),
        ),
    )
    print(
        "Verified timings",
        panel,
        size,
        len(cold),
        "fresh process",
        len(warm),
        "ordered local query replays",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["all", "probe"])
    p.add_argument("panel", nargs="?")
    p.add_argument("size", type=int, nargs="?")
    p.add_argument("--id")
    a = p.parse_args()
    if a.action == "probe":
        print(json.dumps(probe(a.panel, a.size, [a.id], 1)))
    else:
        for i, name in enumerate(PANELS):
            for target in (500, 425) if i % 2 == 0 else (425, 500):
                build(name, target)
                measure(name, target)
