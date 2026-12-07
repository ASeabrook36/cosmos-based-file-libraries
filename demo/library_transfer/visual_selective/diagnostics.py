"""Trace every full-versus-selective top-five disagreement to its exact source pages and candidate scores."""

from collections import Counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.visual_index import outcomes, prepare, rank, weights

from .sources import COLLECTIONS, OUT, all_pages


def trace(query, allowed, pool, base, patches, ids):
    ordinary = rank.positions(base, len(ids))
    v = allowed[rank.order(pool[allowed] @ rank.unit_mean(query))[:32]]
    choices = np.union1d(base[:32], v)
    scored = np.intersect1d(choices, allowed)
    x = query.astype(np.float32).T
    val = [(patches[i].astype(np.float32) @ x).max(axis=0).sum(dtype=np.float32) for i in scored]
    ordered = scored[rank.order(np.array(val))]
    ranks = {int(i): n for n, i in enumerate(ordered, 1)}
    receipts = {
        ids[i]: dict(
            ordinaryRank=int(ordinary[i]),
            visualRank=ranks.get(int(i)),
            score=1 / (60 + int(ordinary[i])) + 1 / (60 + ranks.get(int(i), int(ordinary[i]))),
        )
        for i in choices
    }
    order = sorted(receipts, key=lambda k: -receipts[k]["score"])
    return order, receipts


def run():
    pages = all_pages()
    ids = [r["id"] for r in pages]
    lookup = {p: i for i, p in enumerate(ids)}
    refs = {k: v for c in COLLECTIONS for k, v in study.read(prepare.OUT / c / "references.json").items()}
    results = load(OUT / "rankings.json.gz")["questions"]
    base = load(prepare.OUT / "rankings/mixed/text.json.gz")["results"]
    docs = {p["id"]: p["file"] for p in pages}
    patches = [np.load(weights.ROOT / "embeddings" / ("p-" + p + ".npy"), allow_pickle=False) for p in ids]
    pool = np.stack([rank.unit_mean(v).astype(np.float16) for v in patches]).astype(np.float32)
    sparse_set = set(study.read(OUT / "subsets.json")["sparse"])
    masks = {"full": np.arange(len(ids)), "sparse": np.asarray(sorted(sparse_set))}
    rows = []
    patterns = Counter()
    for qid, methods in results.items():
        ref = refs[qid]
        required = ref["pages"]
        correct = {m: outcomes.count(ref, methods[m], ids, docs).get("all5") for m in masks}
        if correct["full"] == correct["sparse"]:
            continue
        q = np.load(weights.ROOT / "embeddings" / ("q-" + qid + ".npy"), allow_pickle=False)
        traces = {}
        ordered = {}
        for m, mask in masks.items():
            ord_, rec = trace(q, mask, pool, np.asarray(base[qid]["passage"], dtype=np.int32), patches, ids)
            assert ord_[:10] == [ids[i] for i in methods[m]], (qid, m)
            traces[m] = rec
            ordered[m] = ord_
        direction = "loss" if correct["full"] else "gain"
        missed = [p for p in required if p not in ordered["sparse"][:5]] if correct["full"] else []
        missing_selected = [p for p in missed if lookup[p] in sparse_set]
        assert all(p in ordered["sparse"] and traces["sparse"][p]["visualRank"] for p in missing_selected)
        entrants = [p for p in ordered["sparse"][:5] if p not in ordered["full"][:5]]
        if correct["full"]:
            patterns["losses"] += 1
            patterns["allMissedStillVisuallyScored"] += bool(missed) and missed == missing_selected
            patterns["anyMissedLackedVisualIndex"] += len(missing_selected) < len(missed)
            if ref["collection"] == "scan":
                patterns["scanLosses"] += 1
                patterns["scanLossNewUnencodedCompetitor"] += any(lookup[p] not in sparse_set for p in entrants)
        rows.append(
            dict(
                id=qid,
                collection=ref["collection"],
                direction=direction,
                required=required,
                missedSparse=missed,
                missedStillScored=missing_selected,
                entrants=entrants,
                unencodedEntrants=[p for p in entrants if lookup[p] not in sparse_set],
                ranks={m: {p: (r.index(p) + 1 if p in r else None) for p in required} for m, r in ordered.items()},
                sourceScores={
                    m: {p: t.get(p) for p in dict.fromkeys([*required, *ordered["full"][:5], *ordered["sparse"][:5]])}
                    for m, t in traces.items()
                },
            )
        )
    compressed = study.read(prepare.OUT / "rankings/mixed/compact-results.json")
    for k, v in compressed["results"]["library"].items():
        if k in ("all", "pdf", "scan"):
            assert (
                v["counts"]["full"]["all5"] == study.read(OUT / "summary.json")["groups"][k]["metrics"]["full"]["all5"]
            )
    study.write_once(
        OUT / "disagreements.json",
        dict(
            method="Post hoc traces of every primary-versus-full discordance. No selection changes.",
            rankHash=study.filehash(OUT / "rankings.json.gz"),
            patterns=dict(patterns),
            rows=rows,
            existingCompressionComparison=dict(
                perSource={
                    k: {m: s["all5"] for m, s in compressed["results"]["library"][k]["counts"].items()}
                    for k in ("all", "pdf", "scan")
                },
                indexCost=compressed["cost"],
                source=study.filehash(prepare.OUT / "rankings/mixed/compact-results.json"),
            ),
        ),
    )
    print(patterns)


if __name__ == "__main__":
    run()
