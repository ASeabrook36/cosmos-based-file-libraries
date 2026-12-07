"""Freeze grants and unscoped packets of original source text for every installed sparse field method."""

import argparse
import hashlib
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.reader import store
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.rerank.packets import flat_groups
from demo.library_transfer.sparse_intake import trial

from .field import CACHE, MODEL, OUT, PANELS, ScopedHybrid, Sources, SparseIndex, method_scores, ranked
from .ingest import binary_root, cache_path, freeze


def questions(panel):
    root = study.RECORDS / PANELS[panel]
    if panel.startswith("U"):
        docs = {q["id"]: q["sourceDocument"] for q in study.read(root / "candidates.json")}
        return [(r["id"], r["question"], docs[r["id"]], r["genre"]) for r in study.read(root / "gold.json")]
    if panel.startswith("Tech"):
        return [
            (r["id"], r["question"], r["sourceDocument"], "IBM TechQA") for r in study.read(root / "questions.json")
        ]
    return [(r["id"], r["question"], r["document"], r["genre"]) for r in study.read(root / "neutral.json")]


def wide_groups(source, scores, inds, near):
    groups = []
    values = dict(zip(inds, scores, strict=True))
    for p in ranked(scores)[:40]:
        i = inds[p]
        hit = source.wide[i]
        groups.append(hit.keys)
        if near:
            alternatives = [j for j in (i - 1, i + 1) if j in values and source.wide[j].doc == hit.doc]
            if alternatives:
                groups.append(source.wide[max(alternatives, key=values.get)].keys)
    return groups


def run(panel):
    freeze()
    out = OUT / panel
    src = Sources(study.RECORDS / PANELS[panel] / "corpus")
    assert study.read(out / "source-lock.json")["documents"] == src.digests
    binary = binary_root(panel)
    receipt = study.read(out / "installation.json")
    assert all(study.filehash(binary / f) == v for f, v in receipt["fieldHashes"].items())
    assert receipt["membershipHash"] == study.filehash(out / "membership.json")
    field = {k: SparseIndex.read(binary / (k + ".npz")) for k in ("plain", "paths", "literal", "concat")}
    mapping = study.read(out / "membership.json")
    real = np.asarray(mapping["real"])
    wrong = np.asarray(mapping["wrong"])
    plain, _ = trial.inputs(src)
    wide = [src.label(u.doc) + "\n" + u.text for u in src.wide]
    # The external sparse worker only tokenizes query text and returns static query weights.
    worker = trial.Worker(MODEL, cache_path(panel))
    warm_start = perf_counter()
    worker.run("query", ["initialize local query tokenizer"])
    worker_warm_s = perf_counter() - warm_start
    key = {"U1": "u1", "U2": "u2"}.get(panel, panel)
    packets = {}
    cases = []
    timing = []
    try:
        with DenseEncoder(CACHE / ("depth-" + key + ".sqlite")) as encoder:
            start = perf_counter()
            local = ScopedHybrid(plain, [u.doc for u in src.flat], encoder)
            broad = ScopedHybrid(wide, [u.doc for u in src.wide], encoder)
            index_s = perf_counter() - start
            try:
                for qid, query, doc, family in questions(panel):
                    assert doc in src.digests
                    # Install/grant file-scoped hybrid postings once, outside the latency measurement.
                    for repo in (local, broad):
                        if doc not in repo.indices:
                            repo.scores("warm file index", np.zeros(384, dtype=np.float32), doc)
                    start = perf_counter()
                    tok = worker.run("query", [query])[0]
                    token_ms = (perf_counter() - start) * 1000
                    start = perf_counter()
                    v = encoder.encode([query], cache=False)[0]
                    dense_ms = (perf_counter() - start) * 1000
                    sparse = {}
                    channel = {}
                    for key, model in field.items():
                        start = perf_counter()
                        sparse[key] = model.score(tok)
                        channel[key] = (perf_counter() - start) * 1000
                    row = dict(id=qid, family=family, file=doc, question=query, arms={})
                    for scope, selected in [("library", None), ("activeFile", doc)]:
                        start = perf_counter()
                        idx, direct = local.scores(query, v, selected)
                        hyb_ms = (perf_counter() - start) * 1000
                        start = perf_counter()
                        ib, sb = broad.scores(query, v, selected)
                        wide_ms = (perf_counter() - start) * 1000
                        start = perf_counter()
                        vals = method_scores(
                            direct,
                            sparse["plain"][idx],
                            sparse["concat"][idx],
                            sparse["paths"],
                            sparse["literal"],
                            real[idx],
                            wrong[idx],
                        )
                        fusion_ms = (perf_counter() - start) * 1000
                        row["arms"][scope] = {}
                        for m in ["wide", *vals]:
                            for near in (False, True):
                                name = m + ("Near" if near else "")
                                start = perf_counter()
                                groups = (
                                    wide_groups(src, sb, ib, near)
                                    if m == "wide"
                                    else flat_groups(src, idx[ranked(vals[m])[:40]], near)
                                )
                                view = src._pack(groups, 900)
                                assert view["tokens"] <= 900
                                ms = (perf_counter() - start) * 1000
                                digest = hashlib.sha256(view["text"].encode()).hexdigest()
                                if digest in packets:
                                    assert packets[digest] == view
                                else:
                                    packets[digest] = view
                                row["arms"][scope][name] = digest
                                extra = {
                                    "plainFusion": ("plain",),
                                    "learnedPath": ("plain", "paths"),
                                    "literalPath": ("plain", "literal"),
                                    "displacedPath": ("plain", "paths"),
                                    "concatFusion": ("concat",),
                                    "sparse": ("plain",),
                                    "concat": ("concat",),
                                }
                                raw = m in ("wide", "hybrid")
                                pure = m in ("sparse", "concat")
                                total = ms + (0 if pure else dense_ms + (wide_ms if m == "wide" else hyb_ms))
                                if not raw:
                                    total += token_ms + sum(channel[f] for f in extra[m])
                                # Charge all shared rank transforms to each fused arm.
                                if not raw and not pure:
                                    total += fusion_ms
                                timing.append(
                                    dict(
                                        id=qid,
                                        scope=scope,
                                        method=name,
                                        tokens=view["tokens"],
                                        totalMs=total,
                                        renderMs=ms,
                                        denseMs=0 if pure else dense_ms,
                                        sparseTokenMs=0 if raw else token_ms,
                                    )
                                )
                    cases.append(row)
            finally:
                local.close()
                broad.close()
    finally:
        worker.close()
    store(out / "packets.json.gz", packets)
    study.write_once(out / "questions-and-views.json", cases)
    if not (out / "cost.json").exists():
        study.qc.save(
            out / "cost.json",
            dict(queryCases=timing, commonCacheAssistedIndexSeconds=index_s, queryWorkerLoadSeconds=worker_warm_s),
        )
    study.write_once(
        out / "rank-lock.json",
        {
            k: study.filehash(out / k)
            for k in (
                "source-lock.json",
                "installation.json",
                "membership.json",
                "packets.json.gz",
                "questions-and-views.json",
                "cost.json",
            )
        },
    )
    print(panel, "sealed", len(cases), "queries and", len(packets), "different source views", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PANELS)
    run(p.parse_args().panel)
