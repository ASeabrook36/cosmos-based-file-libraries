"""Build and freeze the production chunker controls with the original trial's scope and reader."""

import argparse
import hashlib
import time
from dataclasses import asdict
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import Resolver
from fli import chunking, extraction

from .engine import NativeIndex, locate_chunks

HERE = Path(__file__).parent.resolve()
PANELS = {
    "primary": ("Primary", "primary"),
    "unscoped": ("Authored-unscoped", "unscoped"),
    "scope-c": ("Published-C", "external-c-scoped"),
    "u1": ("U1", "u1-base"),
    "u2": ("U2", "u2-base"),
}
ARMS = ["flat", "structure", "currentV1", "currentV1Nearby"]


def prepare(name):
    panel, parent = PANELS[name]
    stage = "current-v1-" + name
    origin = study.root_for(parent)
    design, original = study.verify_seal(origin)
    fixture = study.ROOT / design["fixture"]
    corpus = fixture / "corpus"
    out = study.root_for(stage)
    out.mkdir(exist_ok=True)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    chunks = []
    titles = {}
    chunks_by_doc = {}
    versions = set()
    for file in sorted(corpus.rglob("*.md")):
        title, current, extraction_version, version = locate_chunks(file, corpus)
        doc = file.relative_to(corpus).as_posix()
        versions.add((extraction_version, version))
        titles[doc] = title
        chunks_by_doc[doc] = current
        chunks.extend(current)
    meta = study.read(fixture / "provenance.json")["files"] if name == "scope-c" else {}
    resolver = Resolver(titles, meta)
    results = []
    runtime = []
    with DenseEncoder(Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")) as encoder:
        indexes = {}
        for i, (qid, q) in enumerate(original.items()):
            full = q["question"]
            resolved = resolver.resolve(full) if name == "scope-c" else None
            query, doc = (resolved.query, resolved.document) if resolved else (full, None)
            if name == "scope-c":
                assert doc and {s["document"] for s in q["flat"]["sources"]} == {doc}
            if doc not in indexes:
                indexes[doc] = NativeIndex(chunks_by_doc[doc] if doc else chunks, titles, encoder)
            output = {a: q[a] for a in ("flat", "structure")}
            for mode in ARMS[2:] if i % 2 == 0 else ARMS[2:][::-1]:
                started = time.perf_counter()
                vector = encoder.encode([query], cache=False)[0]
                embedded = time.perf_counter()
                packet = indexes[doc].packet(query, vector, mode == "currentV1Nearby")
                runtime.append(
                    dict(
                        id=qid,
                        arm=mode,
                        ms=(time.perf_counter() - started) * 1000,
                        embeddingMs=(embedded - started) * 1000,
                    )
                )
                assert doc is None or all(s["document"] == doc for s in packet["sources"])
                output[mode] = packet
            results.append(dict(id=qid, question=full, resolvedDocument=doc, arms=output))
        for index in indexes.values():
            index.hybrid.db.close()
    raw = out / "reader-packets.json"
    study.write_once(raw, results)
    audit = dict(
        panel=panel,
        corpus=design["fixture"],
        versions=sorted([list(v) for v in versions]),
        totalChunks=len(chunks),
        fileCount=len(titles),
        allNativeChunkSequencesEqual=True,
        sourceCharacterReceipts=[
            dict(
                document=z.document,
                index=z.index,
                nativeText=z.text,
                heading=z.heading,
                revision=z.revision,
                nativeSHA256=hashlib.sha256(z.text.encode()).hexdigest(),
                pieces=[asdict(p) for p in z.pieces],
            )
            for z in chunks
        ],
    )
    study.write_once(out / "chunk-audit.json", audit)
    timing = out / "retrieval-timings.json"
    if not timing.exists():
        study.write_once(timing, dict(queries=runtime, medianMs=median(z["ms"] for z in runtime)))
    args = SimpleNamespace(
        stage=stage,
        arms=ARMS,
        cap=900,
        reuse_baselines=parent,
        packets_file=raw,
        seal_file=[
            HERE / "engine.py",
            HERE / "trial.py",
            HERE / "protocol.md",
            Path(chunking.__file__),
            Path(extraction.__file__),
            raw,
            origin / "freeze.json",
            origin / "packets.json",
            out / "chunk-audit.json",
        ],
    )
    study.freeze(args, out, fixture)
    print(name, len(titles), "files", len(chunks), "native chunks", len(results), "questions", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panels", nargs="+", choices=PANELS)
    for name in cli.parse_args().panels:
        prepare(name)
