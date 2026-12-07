"""Score page-vector candidates in a bounded shortlist, keeping page identities and metrics separate."""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store

from . import prepare, text_rank, weights

METHODS = ("passage", "page", "pooled", "pooledHybrid", "maxsimHybrid")


def order(arr):
    return np.argsort(-arr, kind="stable")


def positions(ranking, n):
    rank = np.full(n, n + 1, dtype=np.int32)
    rank[ranking] = np.arange(1, len(ranking) + 1)
    return rank


def unit_mean(v):
    avg = np.mean(v, axis=0, dtype=np.float32)
    return avg / max(float(np.linalg.norm(avg)), 1e-8)


def rank(q, pooled, patches, base, whole, candidates):
    # base and whole contain global page positions in original descending score order.
    # Within-file sensitivity keeps identical passage/page scoring statistics, restricting candidate pages.
    ix = np.asarray(candidates, dtype=np.int32)
    keep = set(ix.tolist())
    base = np.asarray([i for i in base if i in keep], dtype=np.int32)
    whole = np.asarray([i for i in whole if i in keep], dtype=np.int32)
    start = perf_counter()
    sim = pooled[ix] @ unit_mean(q)
    pooled_order = ix[order(sim)]
    a = perf_counter()
    base_rank = positions(base, len(patches))
    pool_rank = positions(pooled_order, len(patches))
    shortlist = np.asarray(sorted(set(base[:32]).union(pooled_order[:32])), dtype=np.int32)
    qT = q.astype(np.float32).T
    scores = np.array([(patches[i].astype(np.float32) @ qT).max(axis=0).sum(dtype=np.float32) for i in shortlist])
    v_positions = positions(shortlist[order(scores)], len(patches))
    fused = shortlist[order(1 / (60 + base_rank[shortlist]) + 1 / (60 + v_positions[shortlist]))]
    b = perf_counter()
    shortlisted = set(fused.tolist())
    merged = [*fused.tolist(), *(int(i) for i in base if i not in shortlisted)]
    simple = ix[order(1 / (60 + base_rank[ix]) + 1 / (60 + pool_rank[ix]))]
    results = dict(
        passage=base[:10].tolist(),
        page=whole[:10].tolist(),
        pooled=pooled_order[:10].tolist(),
        pooledHybrid=simple[:10].tolist(),
        maxsimHybrid=merged[:10],
    )
    return results, dict(
        pooledMs=(a - start) * 1000,
        shortlistMs=(b - a) * 1000,
        totalVectorRankMs=(perf_counter() - start) * 1000,
        candidates=len(shortlist),
    )


def run(universe):
    root = prepare.OUT
    dependencies = {}
    for c in text_rank.UNIVERSES[universe]:
        folder = root / c
        for name in ("ready.json", "encoding-complete.json"):
            dependencies[c + "/" + name] = study.filehash(folder / name)
    sealed = {
        str(p.relative_to(study.ROOT)): study.filehash(p)
        for p in (
            Path(__file__),
            Path(text_rank.__file__),
            Path(__file__).with_name("encode.py"),
            Path(__file__).with_name("protocol.md"),
        )
    }
    dest = root / "rankings" / universe
    text_file = dest / "text.json.gz"
    dependencies["text"] = study.filehash(text_file)
    study.write_once(dest / "candidate-lock.json", dict(dependencies=dependencies, code=sealed, methods=list(METHODS)))
    data = load(text_file)
    ids = data["ids"]
    pages, questions, _ = text_rank.inputs(universe)
    assert ids == [r["id"] for r in pages]
    patches = []
    total_bytes = 0
    lookup = {}
    provenance = {}
    for c in text_rank.UNIVERSES[universe]:
        folder = root / c
        manifest = study.read(folder / "encoding-complete.json")
        assert manifest["config"] == study.filehash(folder / "encoding/encoding-lock.json")
        for f, h in manifest["records"].items():
            ref = folder / "encoding" / f
            assert study.filehash(ref) == h
            provenance[f[:-5]] = study.read(ref)

    def vectors(key):
        p = weights.ROOT / "embeddings" / (key + ".npy")
        assert study.filehash(p) == provenance[key]["embedding"]
        return np.load(p, allow_pickle=False)

    for i, r in enumerate(pages):
        v = vectors("p-" + r["id"])
        patches.append(v)
        total_bytes += v.nbytes
        lookup.setdefault(r["file"], []).append(i)
    pooled = np.stack([unit_mean(v).astype(np.float16) for v in patches])
    pool_bytes = pooled.nbytes
    # Reproduce the published compact 128-coordinate representation after half-precision storage.
    pooled = pooled.astype(np.float32)
    groups = {"library": {}, "file": {}}
    timings = []
    for q in questions:
        qid = q["id"]
        qv = vectors("q-" + qid)
        t = data["results"][qid]
        full, timing = rank(qv, pooled, patches, t["passage"], t["page"], range(len(ids)))
        groups["library"][qid] = full
        timings.append(dict(id=qid, **timing))
    # Known-file sensitivity starts only after every full-library result has been determined.
    references = {
        q: r for c in text_rank.UNIVERSES[universe] for q, r in study.read(root / c / "references.json").items()
    }
    for q in questions:
        qid = q["id"]
        t = data["results"][qid]
        fixed, _ = rank(vectors("q-" + qid), pooled, patches, t["passage"], t["page"], lookup[references[qid]["file"]])
        groups["file"][qid] = fixed
    store(dest / "visual.json.gz", dict(ids=ids, rankings=groups))
    if not (dest / "visual-cost.json").is_file():
        study.qc.save(
            dest / "visual-cost.json",
            dict(
                pooledBytes=pool_bytes,
                patchBytes=total_bytes,
                queries=timings,
                storedDtype="float16",
                arithmeticDtype="float32",
                encoderRevision=weights.REVISION,
                sourceEncodeSeconds=sum(provenance["p-" + k]["encodeSeconds"] for k in ids),
                queryEncodeSeconds=sum(provenance["q-" + q["id"]]["encodeSeconds"] for q in questions),
            ),
        )
    print(universe, len(ids), len(questions), "ranked", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("universe", choices=text_rank.UNIVERSES)
    run(p.parse_args().universe)
