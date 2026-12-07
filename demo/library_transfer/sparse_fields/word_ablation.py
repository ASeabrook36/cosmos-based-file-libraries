"""Separate printed and inferred vocabulary without changing learned weights or using labels at index time."""

import argparse
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.rerank.packets import flat_groups
from demo.library_transfer.sparse_intake import trial

from .field import CACHE, HERE, MODEL, OUT, PANELS, ScopedHybrid, Sources, SparseIndex, ranked
from .ingest import binary_root, cache_path, collect


def split(index, literal):
    bytype = {"printed": [([], []) for _ in range(index.n)], "inferred": [([], []) for _ in range(index.n)]}
    for j, term in enumerate(index.terms):
        left, right = index.offsets[j : j + 2]
        for i, v in zip(index.rows[left:right], index.weights[left:right], strict=True):
            ids, vs = bytype["printed" if term in literal[i] else "inferred"][i]
            ids.append(term)
            vs.append(v)
    result = {k: SparseIndex.encode(v) for k, v in bytype.items()}
    assert sum(len(x.rows) for x in result.values()) == len(index.rows)
    return result


def run(panel):
    base = OUT / panel
    out = base / "word-ablation"
    out.mkdir(exist_ok=True)
    study.write_once(
        out / "freeze.json",
        {
            str(p.relative_to(study.ROOT)): study.filehash(p)
            for p in (
                HERE / "word-ablation.md",
                HERE / "word_ablation.py",
                base / "installation.json",
                base / "source-lock.json",
                base / "rank-lock.json",
            )
        },
    )
    source = Sources(study.RECORDS / PANELS[panel] / "corpus")
    assert source.digests == study.read(base / "source-lock.json")["documents"]
    texts, _ = trial.inputs(source)
    root = binary_root(panel)
    src_index = SparseIndex.read(root / "plain.npz")
    worker = trial.Worker(MODEL, cache_path(panel))
    result = []
    new_views = {}
    snapshot = load(base / "packets.json.gz")
    try:
        worker.run("query", ["initialize tokenizer"])
        t = perf_counter()
        literal = [set(x[0]) for x in collect(worker, "query", texts)]
        mapping = split(src_index, literal)
        ms = perf_counter() - t
        for name, index in mapping.items():
            index.write(root / (name + ".npz"))
        metadata = {
            k: dict(
                postings=len(x.rows),
                bytes=(root / (k + ".npz")).stat().st_size,
                sha256=study.filehash(root / (k + ".npz")),
            )
            for k, x in mapping.items()
        }
        study.write_once(out / "field-lock.json", metadata)
        if not (out / "split-cost.json").exists():
            study.qc.save(out / "split-cost.json", dict(sourceTokenizationAndSplitSeconds=ms))
        config = study.read(base / "questions-and-views.json")
        key = {"U1": "u1", "U2": "u2"}.get(panel, panel)
        with DenseEncoder(CACHE / ("depth-" + key + ".sqlite")) as encoder:
            ordinary = ScopedHybrid(texts, [u.doc for u in source.flat], encoder)
            try:
                for q in config:
                    body = q["question"]
                    token = worker.run("query", [body])[0]
                    v = encoder.encode([body], cache=False)[0]
                    scores = {k: i.score(token) for k, i in mapping.items()}
                    full = src_index.score(token)
                    assert np.allclose(scores["printed"] + scores["inferred"], full, rtol=1e-5, atol=1e-7)
                    item = {**q, "arms": {}}
                    for scope, doc in (("library", None), ("activeFile", q["file"])):
                        ix, hyb = ordinary.scores(body, v, doc)
                        stored = {}
                        for k, score in {"sparse": full, **scores}.items():
                            for fusion in (False, True):
                                current = (
                                    0.55 * trial.rerank_scores(score[ix]) + 0.45 * trial.rerank_scores(hyb)
                                    if fusion
                                    else score[ix]
                                )
                                order = ix[ranked(current)[:40]]
                                for near in (False, True):
                                    m = (
                                        ("plainFusion" if fusion else "sparse")
                                        if k == "sparse"
                                        else k + ("Fusion" if fusion else "")
                                    ) + ("Near" if near else "")
                                    view = source._pack(flat_groups(source, order, near), 900)
                                    h = study.qc.digest(view["text"].encode())
                                    if k == "sparse":
                                        assert h == q["arms"][scope][m] and view == snapshot[h]
                                    if h not in snapshot:
                                        new_views[h] = view
                                    stored[m] = h
                        item["arms"][scope] = stored
                    result.append(item)
            finally:
                ordinary.close()
    finally:
        worker.close()
    store(out / "additional-packets.json.gz", new_views)
    study.write_once(out / "questions-and-views.json", result)
    study.write_once(
        out / "rank-lock.json",
        {
            k: study.filehash(out / k)
            for k in ("additional-packets.json.gz", "questions-and-views.json", "field-lock.json", "freeze.json")
        },
    )
    print(panel, len(result), len(new_views), "additional packets", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    run(p.parse_args().panel)
