"""Run matched-storage selective visual indexes with an ordinary rank for every unencoded page."""

from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.visual_index import prepare, rank, weights

from .sources import COLLECTIONS, OUT, POLICIES, all_pages, install


def search(query, qmean, pooled, patches, base, allowed, cached=None):
    start = perf_counter()
    if not len(allowed):
        return base[:10].tolist(), {"totalMs": (perf_counter() - start) * 1000, "maxSimMs": 0.0, "patchPages": 0}
    v = allowed[rank.order(pooled @ qmean)[:32]]
    shortlist = np.union1d(base[:32], v)
    available = np.intersect1d(shortlist, allowed, assume_unique=True)
    t = perf_counter()
    scores = []
    for i in available:
        if cached is not None and i in cached:
            score = cached[i]
        else:
            score = (patches[i].astype(np.float32) @ query).max(axis=0).sum(dtype=np.float32)
            if cached is not None:
                cached[i] = score
        scores.append(score)
    end = perf_counter()
    order = available[rank.order(np.asarray(scores))]
    ordinary = rank.positions(base, len(patches))
    visual = ordinary.copy()
    visual[order] = np.arange(1, len(order) + 1)
    score = 1 / (60 + ordinary[shortlist]) + 1 / (60 + visual[shortlist])
    leaders = shortlist[rank.order(score)].tolist()
    if len(leaders) < 10:
        seen = set(leaders)
        leaders.extend(i for i in base.tolist() if i not in seen)
    return leaders[:10], {
        "totalMs": (perf_counter() - start) * 1000,
        "maxSimMs": (end - t) * 1000,
        "patchPages": len(order),
    }


def run():
    install()
    root = prepare.OUT / "rankings" / "mixed"
    base = load(root / "text.json.gz")
    existing = load(root / "visual.json.gz")
    pages = all_pages()
    assert base["ids"] == existing["ids"] == [p["id"] for p in pages]
    qs = [q for c in COLLECTIONS for q in study.read(prepare.OUT / c / "questions.json")]
    manifests = {c: study.read(prepare.OUT / c / "encoding-complete.json")["records"] for c in COLLECTIONS}

    def vector(c, key):
        path = weights.ROOT / "embeddings" / (key + ".npy")
        receipt = prepare.OUT / c / "encoding" / (key + ".json")
        assert study.filehash(receipt) == manifests[c][receipt.name]
        assert study.filehash(path) == study.read(receipt)["embedding"]
        return np.load(path, allow_pickle=False)

    patches = [vector(p["collection"], "p-" + p["id"]) for p in pages]
    full_pool = np.stack([rank.unit_mean(v).astype(np.float16) for v in patches]).astype(np.float32)
    masks = {k: np.asarray(v, dtype=np.int32) for k, v in study.read(OUT / "subsets.json").items()}
    pools = {k: full_pool[m] for k, m in masks.items()}
    timed = ["full", *POLICIES, *(f"{p}-{c}-0" for p in POLICIES for c in ("global", "format"))]
    groups = {q["id"]: c for c in COLLECTIONS for q in study.read(prepare.OUT / c / "questions.json")}
    rankings, timings = {}, []
    for j, q in enumerate(qs):
        qid = q["id"]
        evidence = np.asarray(base["results"][qid]["passage"], dtype=np.int32)
        query = vector(groups[qid], "q-" + qid)
        qT = query.astype(np.float32).T
        mean = rank.unit_mean(query)
        rounds = timed[j % len(timed) :] + timed[: j % len(timed)]
        round_time, result = {}, {}
        for name in rounds:
            result[name], round_time[name] = search(qT, mean, pools[name], patches, evidence, masks[name])
        cache = {}
        for name, mask in masks.items():
            if name not in result:
                result[name], _ = search(qT, mean, pools[name], patches, evidence, mask, cache)
        assert result["full"] == existing["rankings"]["library"][qid]["maxsimHybrid"], qid
        assert result["ordinary"] == existing["rankings"]["library"][qid]["passage"], qid
        rankings[qid] = result
        timings.append({"id": qid, "methods": round_time})
        if (j + 1) % 50 == 0:
            print(j + 1, "/", len(qs), flush=True)
    store(OUT / "rankings.json.gz", {"ids": base["ids"], "questions": rankings})
    if not (OUT / "rank-times.json").exists():
        study.qc.save(OUT / "rank-times.json", timings)
    study.write_once(
        OUT / "rank-lock.json",
        {
            p.name: study.filehash(p)
            for p in [
                OUT / n
                for n in (
                    "freeze.json",
                    "features.json",
                    "subsets.json",
                    "rankings.json.gz",
                    "rank-times.json",
                    "cue-timing.json",
                )
            ]
        },
    )
    print("Compared all", len(qs), "ordinary and full rankings with the original frozen results.", flush=True)


if __name__ == "__main__":
    run()
