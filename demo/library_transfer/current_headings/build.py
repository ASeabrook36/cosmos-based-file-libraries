"""Keep the actual production projection and rendering fixed; ablate only searchable metadata."""

import argparse
import gzip
import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.current_baseline import engine
from demo.library_transfer.current_baseline.physical import load, paths
from demo.library_transfer.current_baseline.sizes import OUT as ORIGINAL
from demo.library_transfer.current_baseline.sizes import REGISTRY
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

HERE = Path(__file__).parent.resolve()
OUT = ORIGINAL / "headings"
ARMS = ("actual", "fileTitleBody", "bodyOnly", "rotatedHeading", "fileTitleOnly")
CACHE = Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")


def h(data):
    return hashlib.sha256(data).hexdigest()


def lock():
    files = [HERE / "protocol.md", HERE / "build.py", HERE / "score.py", ORIGINAL / "lock.json"]
    for name in REGISTRY:
        files.extend(
            [
                ORIGINAL / name / "physical-425.json",
                ORIGINAL / name / "packets.json",
                ORIGINAL / "crossover" / name / "orders.json.gz",
            ]
        )
    OUT.mkdir(exist_ok=True)
    study.write_once(
        OUT / "lock.json", dict(arms=list(ARMS), files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files})
    )


def forms(chunks, stored):
    distinct = defaultdict(list)
    for chunk in chunks:
        if chunk.heading and chunk.heading not in distinct[chunk.document]:
            distinct[chunk.document].append(chunk.heading)
    rotate = {doc: dict(zip(names, names[1:] + names[:1], strict=True)) for doc, names in distinct.items()}
    out = {arm: [] for arm in ARMS}
    occurrence = set()
    counts = Counter()
    for c, actual in zip(chunks, stored, strict=True):
        label, sep, body = actual.partition("\n")
        assert sep and body == c.text and label.startswith(c.document + " | ")
        file_title = label.removeprefix(c.document + " | ")
        replacement = c.heading
        if c.heading:
            prefix = c.heading + "\n"
            assert c.text.startswith(prefix) and c.pieces[0].start == 0 and c.pieces[0].end == len(c.heading)
            body = c.text[len(prefix) :]
            replacement = rotate[c.document][c.heading]
            occ = (c.document, c.pieces[0].line)
            counts["heading"] += 1
            counts["repeatedSourceHeading"] += int(occ in occurrence)
            counts["nonTitleHeading"] += int(c.heading.casefold() != file_title.casefold())
            counts["rotatedChanged"] += int(replacement != c.heading)
            occurrence.add(occ)
        counts["chunks"] += 1
        out["actual"].append(actual)
        out["fileTitleBody"].append(label + "\n" + body)
        out["bodyOnly"].append(body)
        out["rotatedHeading"].append(label + "\n" + ((replacement + "\n") if replacement else "") + body)
        out["fileTitleOnly"].append(label)
    counts["uniqueHeadingLocations"] = len(occurrence)
    counts["documents"] = len({c.document for c in chunks})
    counts["documentsWithTwoDistinctHeadings"] = sum(len(xs) >= 2 for xs in distinct.values())
    return out, counts


def build(label):
    stage, manifest, _ = paths(label, 425)
    meta = study.read(manifest)
    for f in meta["files"]:
        assert study.filehash(stage / f["name"]) == f["sha256"]
    queries = study.read(stage / "queries.json")
    assert study.filehash(stage / "queries.json") == meta["queryDescriptionsSHA256"]
    old = {r["id"]: r["arms"]["v425Nearby"] for r in study.read(ORIGINAL / label / "packets.json")}
    orders = json.loads(gzip.decompress((ORIGINAL / "crossover" / label / "orders.json.gz").read_bytes()))["425"]
    fixture = study.ROOT / study.read(study.root_for(REGISTRY[label][1]) / "design.json")["fixture"] / "corpus"
    originals = {
        f.relative_to(fixture).as_posix(): (study.filehash(f), f.read_text().splitlines())
        for f in fixture.rglob("*.md")
    }
    by_scope = defaultdict(list)
    for qid, q in queries.items():
        by_scope[q["scope"]].append((qid, q["query"]))
    records = {qid: {} for qid in queries}
    reach = Counter()
    stats = []
    with DenseEncoder(CACHE) as encoder:
        for scope, members in by_scope.items():
            base = load(stage / scope)
            stored = [body for (body,) in base.hybrid.db.execute("SELECT body FROM item ORDER BY rowid")]
            source, counts = forms(base.chunks, stored)
            reach.update(counts)
            vecs = {qid: encoder.encode([query])[0] for qid, query in members}
            for arm in ARMS:
                started = time.perf_counter()
                before = encoder.inferred
                if arm == "actual":
                    idx = base
                else:
                    idx = engine.NativeIndex.__new__(engine.NativeIndex)
                    idx.chunks = base.chunks
                    idx.hybrid = Hybrid(source[arm], encoder)
                stats.append(
                    dict(
                        scope=scope,
                        arm=arm,
                        vectors=len(idx.chunks),
                        indexedBytes=sum(len(s.encode()) for s in source[arm]),
                        inferred=encoder.inferred - before,
                        buildSeconds=round(time.perf_counter() - started, 3),
                    )
                )
                for qid, query in members:
                    start = time.perf_counter()
                    scores = idx.hybrid.scores(query, vecs[qid])
                    ranked = [int(n) for n in np.argsort(-scores, kind="stable")]
                    packet = idx.packet(query, vecs[qid], neighbor=True, budget=900)
                    if arm == "actual":
                        assert ranked == orders[qid]["rank"]
                        full = []
                        for i in ranked:
                            full.append(i)
                            adjacent = [
                                j
                                for j in (i - 1, i + 1)
                                if 0 <= j < len(ranked) and idx.chunks[j].document == idx.chunks[i].document
                            ]
                            if adjacent:
                                full.append(max(adjacent, key=lambda j: scores[j]))
                        assert list(dict.fromkeys(full)) == orders[qid]["neighbor"]
                        assert all(packet[k] == old[qid][k] for k in ("text", "tokens", "sources", "chunks"))
                    study.check_sources(packet, originals, 900)
                    records[qid][arm] = dict(
                        packet=packet,
                        rankingSHA=h(json.dumps(ranked).encode()),
                        firstCandidate=ranked[0],
                        rankReplayPackAndVerificationMs=round((time.perf_counter() - start) * 1000, 3),
                    )
                if arm != "actual":
                    idx.hybrid.db.close()
            base.hybrid.db.close()
    folder = OUT / label
    folder.mkdir(exist_ok=True)
    data = gzip.compress(json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
    path = folder / "packets.json.gz"
    if path.exists():
        raise FileExistsError("Preserving frozen receipts: " + str(path))
    path.write_bytes(data)
    study.write_once(
        folder / "seal.json",
        dict(
            panel=REGISTRY[label][0],
            questions=len(queries),
            packetsSHA256=h(data),
            sourceIdentitiesPreserved=True,
            fullOriginalRanksReplayed=True,
            reach=reach,
            scopeStats=stats,
        ),
    )
    print("Frozen", label, len(records), "questions", dict(reach), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("lock", "build"))
    p.add_argument("panels", nargs="*")
    args = p.parse_args()
    if args.action == "lock":
        lock()
    else:
        for f, d in study.read(OUT / "lock.json")["files"].items():
            assert study.filehash(study.ROOT / f) == d
        for label in args.panels or REGISTRY:
            if not (OUT / label / "seal.json").exists():
                build(label)
