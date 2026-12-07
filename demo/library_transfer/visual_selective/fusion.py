"""Retrospective rank-list midpoint check, retaining sealed page selections, questions and comparators."""

from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.visual_index import outcomes, prepare, rank, weights

from .sources import COLLECTIONS, HERE, OUT, POLICIES, all_pages


def run():
    refs = {q: r for c in COLLECTIONS for q, r in study.read(prepare.OUT / c / "references.json").items()}
    deps = [Path(__file__), HERE / "fusion-sensitivity.md", OUT / "rank-lock.json", OUT / "disagreements.json"]
    study.write_once(OUT / "fusion-lock.json", {str(p.relative_to(study.ROOT)): study.filehash(p) for p in deps})
    pages = all_pages()
    ids = [r["id"] for r in pages]
    docs = {p["id"]: p["file"] for p in pages}
    masks = {k: np.array(ix, dtype=np.int32) for k, ix in study.read(OUT / "subsets.json").items()}
    orig = load(OUT / "rankings.json.gz")
    start = load(prepare.OUT / "rankings/mixed/text.json.gz")
    assert orig["ids"] == start["ids"] == ids
    patches = [np.load(weights.ROOT / "embeddings" / ("p-" + p + ".npy"), allow_pickle=False) for p in ids]
    pool = np.stack([rank.unit_mean(v).astype(np.float16) for v in patches]).astype(np.float32)
    vals = {}
    groups = defaultdict(list)
    for qid, old in orig["questions"].items():
        base = np.array(start["results"][qid]["passage"], dtype=np.int32)
        br = rank.positions(base, len(ids))
        q = np.load(weights.ROOT / "embeddings" / ("q-" + qid + ".npy"), allow_pickle=False)
        qT = q.astype(np.float32).T
        sr = {}
        out = {}
        pooled = pool @ rank.unit_mean(q)
        for name, s in masks.items():
            if not len(s):
                out[name] = base[:10].tolist()
                assert out[name] == old[name]
                continue
            candidates = np.union1d(base[:32], s[rank.order(pooled[s])[:32]])
            evaluated = np.intersect1d(candidates, s)
            for i in evaluated:
                if i not in sr:
                    sr[i] = (patches[i].astype(np.float32) @ qT).max(axis=0).sum(dtype=np.float32)
            vd = evaluated[rank.order(np.asarray([sr[i] for i in evaluated]))]
            original = br.copy()
            original[vd] = np.arange(1, len(vd) + 1)

            def fuse(value, candidates=candidates, br=br):
                score = 1 / (60 + br[candidates]) + 1 / (60 + value[candidates])
                return candidates[rank.order(score)][:10].tolist()

            assert fuse(original) == old[name], (qid, name)
            rank2 = np.full(len(ids), (len(vd) + 1) / 2)
            rank2[vd] = np.arange(1, len(vd) + 1)
            out[name] = fuse(rank2)
            if name == "full":
                assert out[name] == old[name]
        vals[qid] = out
        r = refs[qid]
        checks = {k: outcomes.count(r, v, ids, docs) for k, v in out.items()}
        checks.update({p + "-primary": outcomes.count(r, old[p], ids, docs) for p in POLICIES})
        row = dict(id=qid, file=r["file"], methods=checks)
        for k in ("all", r["collection"], r["panel"], r["collection"] + "/" + r["panel"]):
            groups[k].append(row)
    store(OUT / "fusion-rankings.json.gz", vals)
    counts = {}
    for k, rows in groups.items():
        counts[k] = dict(
            n=len(rows),
            eligible=sum("all5" in r["methods"]["ordinary"] for r in rows),
            all5={m: sum(r["methods"][m].get("all5", False) for r in rows) for m in rows[0]["methods"]},
            paired={
                p: {
                    c: outcomes.paired(rows, "all5", c, p)
                    for c in ("ordinary", "full", p + "-primary", p + "-global-0", p + "-format-0")
                }
                for p in POLICIES
            },
        )
    study.write_once(
        OUT / "fusion-summary.json",
        dict(
            groups=counts,
            rankHash=study.filehash(OUT / "fusion-rankings.json.gz"),
            lock=study.filehash(OUT / "fusion-lock.json"),
        ),
    )
    print({k: [v["all5"][n] for n in ("ordinary", "full", "sparse", "sparseImage")] for k, v in counts.items()})


if __name__ == "__main__":
    run()
