"""Compare three frozen page encodings using the original shortlist, rankings, and source addresses."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store

from . import compress, outcomes, prepare, rank, text_rank, weights

METHODS = ("compact", "ordered", "fullInt8")


class QuantizedPage:
    def __init__(self, codes, scales):
        self.codes = codes
        self.scales = scales

    def astype(self, dtype):
        assert dtype == np.float32
        return compress.decode(self.codes, self.scales)


def score(universe):
    root = prepare.OUT
    dest = root / "rankings" / universe
    full = load(dest / "visual.json.gz")
    base = load(dest / "text.json.gz")
    pages, questions, _ = text_rank.inputs(universe)
    ids = full["ids"]
    assert ids == base["ids"] == [r["id"] for r in pages]
    records = {}
    refs = {}
    for c in text_rank.UNIVERSES[universe]:
        records.update({r["id"]: r for r in study.read(root / c / "compact.json")})
        refs.update(study.read(root / c / "references.json"))
    docs = {r["id"]: r["file"] for r in pages}
    files = defaultdict(list)
    patches = {k: [] for k in METHODS}
    pooled = []
    for i, p in enumerate(pages):
        key = p["id"]
        files[p["file"]].append(i)
        raw = weights.ROOT / "embeddings" / ("p-" + key + ".npy")
        original = study.read(root / p["collection"] / "encoding" / ("p-" + key + ".json"))
        assert study.filehash(raw) == original["embedding"]
        pooled.append(rank.unit_mean(np.load(raw, allow_pickle=False)).astype(np.float16))
        compact = weights.ROOT / "compact" / ("p-" + key + ".npz")
        assert study.filehash(compact) == records[key]["sha256"]
        with np.load(compact, allow_pickle=False) as v:
            for m, tag, scale in (("compact", "compact", "compactScales"), ("ordered", "ordered", "orderedScales"),
                                   ("fullInt8", "full", "scales")):
                patches[m].append(QuantizedPage(v[tag], v[scale]))
    pooled = np.stack(pooled).astype(np.float32)
    source_rank = {}
    results = {}
    timing = defaultdict(list)
    for scope in ("library", "file"):
        groups = defaultdict(list)
        source_rank[scope] = {}
        for q in questions:
            key = q["id"]
            ref = refs[key]
            t = base["results"][key]
            before = full["rankings"][scope][key]
            path = weights.ROOT / "embeddings" / ("q-" + key + ".npy")
            expected = study.read(root / ref["collection"] / "encoding" / ("q-" + key + ".json"))
            assert study.filehash(path) == expected["embedding"]
            query = np.load(path, allow_pickle=False)
            candidates = range(len(ids)) if scope == "library" else files[ref["file"]]
            rankings = dict(passage=before["passage"], full=before["maxsimHybrid"])
            for method in METHODS:
                reranked, cost = rank.rank(query, pooled, patches[method], t["passage"], t["page"], candidates)
                assert all(reranked[k] == before[k] for k in ("passage", "page", "pooled", "pooledHybrid"))
                rankings[method] = reranked["maxsimHybrid"]
                if scope == "library":
                    timing[method].append(cost["totalVectorRankMs"])
            source_rank[scope][key] = rankings
            row = dict(file=ref["file"], methods={m: outcomes.count(ref, r, ids, docs) for m, r in rankings.items()})
            for gr in {"all", ref["collection"], ref["panel"], ref["collection"] + "/" + ref["panel"], ref["family"]}:
                groups[gr].append(row)
        results[scope] = {}
        for gr, rows in groups.items():
            metrics = ("all1", "all3", "all5", "any1", "any3", "any5", "file1", "file3", "file5")
            results[scope][gr] = dict(
                n=len(rows), eligible=sum("all5" in r["methods"]["full"] for r in rows),
                counts={m: {k: sum(r["methods"][m].get(k, False) for r in rows) for k in metrics}
                        for m in ("passage", "full", *METHODS)},
                paired={b: {m: {k: outcomes.paired(rows, k, b, m) for k in ("all1", "all5")}
                            for m in METHODS} for b in ("passage", "full")},
            )
    store(dest / "compact-rankings.json.gz", dict(ids=ids, rankings=source_rank))
    sizes = {k: sum(r[k] for r in records.values()) for k in ("compactBytes", "orderedBytes", "fullInt8Bytes", "fullHalfBytes")}
    cost = dict(sizes, pooledBytes=len(ids)*pooled.shape[1]*2,
                clusterBuildSeconds=sum(r["seconds"] for r in records.values()),
                medianVectorRankMs={k: median(v) for k, v in timing.items()})
    saved = dest / "compact-cost.json"
    if not saved.exists():
        study.qc.save(saved, cost)
    eligible = all(results["library"][c]["paired"]["full"]["compact"]["all5"]["gainPP"] >= -2
                   for c in text_rank.UNIVERSES[universe])
    report = dict(universe=universe, results=results, cost=study.read(saved),
                  meetsStorageAndRecallTarget=eligible and sizes["fullHalfBytes"] >= 10*sizes["compactBytes"],
                  protocol=study.filehash(Path(__file__).with_name("compression.md")),
                  original=study.filehash(dest / "visual.json.gz"), rankings=study.filehash(dest / "compact-rankings.json.gz"))
    study.write_once(dest / "compact-results.json", report)
    print(universe, {k: v["all5"] for k, v in results["library"]["all"]["counts"].items()}, cost, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("universe", choices=text_rank.UNIVERSES)
    score(p.parse_args().universe)
