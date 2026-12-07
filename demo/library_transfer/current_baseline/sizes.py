"""Independent local size/overlap sensitivity using the production chunker itself."""

import argparse
import hashlib
from collections import defaultdict
from functools import partial
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import GEOMETRY_SEAL, ProofCoverage
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import Resolver
from fli.chunking import Chunker

from . import engine
from .format_coverage import adjusted
from .trial import HERE, PANELS

REGISTRY = {**PANELS, "scope-b": ("Published-B", "external-b-scoped")}
SETTINGS = [(500, 50), (190, 30), (425, 50)]
OUT = study.RECORDS / "current-v1-size-study"


def lock():
    OUT.mkdir(exist_ok=True)
    source = {
        str(p.relative_to(study.ROOT)): study.filehash(p)
        for p in [Path(__file__), HERE / "size-protocol.md", HERE / "engine.py", HERE / "format_coverage.py"]
    }
    for panel, base in REGISTRY.values():
        root = study.root_for(base)
        design, _ = study.verify_seal(root)
        for path in [
            root / "questions.json",
            root / "packets.json",
            root / "freeze.json",
            study.ROOT / design["fixture"] / "gold.json",
        ]:
            source[str(path.relative_to(study.ROOT))] = study.filehash(path)
    study.write_once(
        OUT / "lock.json",
        dict(
            settings=[list(v) for v in SETTINGS],
            panels={k: list(v) for k, v in REGISTRY.items()},
            sourceLock=GEOMETRY_SEAL,
            files=source,
        ),
    )


def build(name):
    panel, base = REGISTRY[name]
    out = OUT / name
    out.mkdir(exist_ok=True)
    design, seed = study.verify_seal(study.root_for(base))
    fixture = study.ROOT / design["fixture"]
    corpus = fixture / "corpus"
    originals = {
        p.relative_to(corpus).as_posix(): (study.filehash(p), p.read_text().splitlines()) for p in corpus.rglob("*.md")
    }
    hash_chunks = {}
    packets = {q: dict(id=q, question=row["question"], arms={}) for q, row in seed.items()}
    with DenseEncoder(Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")) as encoder:
        for target, overlap in SETTINGS:
            docs = {}
            titles = {}
            for path in sorted(corpus.rglob("*.md")):
                doc = path.relative_to(corpus).as_posix()
                with patch.object(engine, "Chunker", partial(Chunker, target=target, overlap=overlap)):
                    titles[doc], docs[doc], _, _ = engine.locate_chunks(path, corpus)
            head = "v" + str(target)
            hash_chunks[head] = {
                doc: [hashlib.sha256(z.text.encode()).hexdigest() for z in chunks] for doc, chunks in docs.items()
            }
            scoped = name.startswith("scope-")
            resolver = Resolver(titles, study.read(fixture / "provenance.json")["files"] if scoped else {})
            indexes = {}
            for qid, row in seed.items():
                q = row["question"]
                resolved = resolver.resolve(q) if scoped else None
                query, doc = (resolved.query, resolved.document) if resolved else (q, None)
                if scoped:
                    assert doc and {s["document"] for s in row["flat"]["sources"]} == {doc}
                if doc not in indexes:
                    candidates = docs[doc] if doc else [z for records in docs.values() for z in records]
                    indexes[doc] = engine.NativeIndex(candidates, titles, encoder)
                vec = encoder.encode([query])[0]
                for near in [False, True]:
                    key = head + ("Nearby" if near else "")
                    packet = indexes[doc].packet(query, vec, near)
                    study.check_sources(packet, originals, 900)
                    packets[qid]["arms"][key] = packet
            for index in indexes.values():
                index.hybrid.db.close()
    if name in PANELS:
        _, existing = study.verify_seal(study.root_for("current-v1-" + name))
        for qid, row in existing.items():
            for arm, old in [("v500", "currentV1"), ("v500Nearby", "currentV1Nearby")]:
                assert all(packets[qid]["arms"][arm][k] == row[old][k] for k in ("tokens", "text", "sources"))
    study.write_once(out / "chunk-digests.json", hash_chunks)
    study.write_once(out / "packets.json", list(packets.values()))
    print("frozen", name, len(packets), flush=True)


def evaluate(name):
    panel, _ = REGISTRY[name]
    out = OUT / name
    rows = study.read(out / "packets.json")
    ev = ProofCoverage(panel)
    adj = adjusted(ev)
    summary = defaultdict(list)
    for q in rows:
        for arm, packet in q["arms"].items():
            y = ev.score(q["id"], packet)
            z = adj.score(q["id"], packet)
            assert not y or z
            summary[arm].append(dict(id=q["id"], strict=y, formatSensitiveCorrected=z, tokens=packet["tokens"]))
    study.write_once(
        out / "exposure.json",
        dict(
            panel=panel,
            arms=summary,
            packetSHA256=study.filehash(out / "packets.json"),
            lockSHA256=study.filehash(OUT / "lock.json"),
        ),
    )
    print(name, {a: sum(z["formatSensitiveCorrected"] is True for z in qs) for a, qs in summary.items()}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["lock", "build", "score"])
    p.add_argument("panels", nargs="*")
    a = p.parse_args()
    if a.phase == "lock":
        lock()
    else:
        seal = study.read(OUT / "lock.json")
        for path, checksum in seal["files"].items():
            assert study.filehash(study.ROOT / path) == checksum
        for n in a.panels or REGISTRY:
            (build if a.phase == "build" else evaluate)(n)
