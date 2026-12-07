"""Compare document-only semantic expansion of plain and source-contextual passage inputs."""

import argparse
import json
import os
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.rerank.packets import flat_groups

HERE = Path(__file__).resolve().parent
PANELS = {
    "primary": ("primary", "Primary"),
    "unscoped": ("unscoped", "Authored-unscoped"),
    "u1": ("u1-base", "U1"),
    "u2": ("u2-base", "U2"),
}


class Worker:
    def __init__(self, folder, cache):
        py = os.environ.get(
            "library_ENCODER_PYTHON", "/private/tmp/fli-threeway-repaired-dec03/encoder/venv/bin/python"
        )
        self.proc = subprocess.Popen(
            [py, str(HERE / "worker.py"), str(folder), str(cache)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def run(self, kind, texts):
        self.proc.stdin.write(json.dumps([kind, texts]) + "\n")
        self.proc.stdin.flush()
        data = self.proc.stdout.readline()
        if not data:
            raise RuntimeError("Local sparse inference stopped")
        return json.loads(data)

    def close(self):
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError("Local encoder failed")
        self.proc.stdout.close()


class Postings:
    def __init__(self, texts, worker):
        self.n = len(texts)
        self.by_term = defaultdict(list)
        for lo in range(0, len(texts), 20):
            for j, (ids, weights) in enumerate(worker.run("document", texts[lo : lo + 20]), lo):
                for k, w in zip(ids, weights, strict=True):
                    self.by_term[k].append((j, w))
        self.index = {
            k: (np.array([j for j, _ in v], dtype=np.int32), np.array([s for _, s in v], dtype=np.float32))
            for k, v in self.by_term.items()
        }
        self.by_term.clear()

    def scores(self, ids, weights):
        out = np.zeros(self.n)
        for k, w in zip(ids, weights, strict=True):
            if k in self.index:
                ids, vals = self.index[k]
                out[ids] += w * vals
        return out

    def size(self):
        return dict(
            terms=len(self.index),
            postings=sum(len(ids) for ids, _ in self.index.values()),
            numericalPayloadBytes=sum(ids.nbytes + v.nbytes for ids, v in self.index.values()) + 4 * len(self.index),
        )


def inputs(e):
    raw = []
    context = []
    for u in e.flat:
        label = e.label(u.doc)
        raw.append(label + "\n" + u.text)
        headings = list(
            dict.fromkeys(s for k in u.keys for s in e.atoms[k].path if s.casefold() != e.titles[u.doc].casefold())
        )
        headers = list(
            dict.fromkeys(
                e.atoms[e.dependencies[k]].text
                for k in u.keys
                if k in e.dependencies and e.dependencies[k] not in u.keys
            )
        )
        extra = []
        current = 0
        for text in headings + headers:
            size = tokens(text) + 1
            if current + size <= 160:
                extra.append(text)
                current += size
        context.append("\n".join([label, *extra, u.text]))
    return raw, context


def rerank_scores(scores):
    order = np.argsort(-scores, kind="stable")
    v = np.empty(len(order))
    v[order] = 12 / (12 + np.arange(len(order)))
    v[scores <= 0] = 0
    return v


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--panel", choices=PANELS, required=True)
    for n in ("model", "cache", "dense-cache", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    a = c.parse_args()
    stage, geo = PANELS[a.panel]
    p = study.root_for(stage)
    d, base = study.verify_seal(p)
    fx = study.ROOT / d["fixture"]
    out = a.out
    out.mkdir(exist_ok=True, parents=True)
    lock = dict(
        files={f.name: study.filehash(f) for f in [HERE / "protocol.md", HERE / "trial.py", HERE / "worker.py"]},
        corpusSeal=study.filehash(p / "freeze.json"),
        model=study.read(a.model / "lock.json"),
    )
    study.write_once(out / "design.json", lock)
    worker = Worker(a.model, a.cache)
    timings = defaultdict(list)
    try:
        with DenseEncoder(a.dense_cache) as dense:
            e = Engine(fx / "corpus", dense)
            try:
                originals, context = inputs(e)
                t = time.perf_counter()
                ordinary = Postings(originals, worker)
                x = time.perf_counter()
                inside = Postings(context, worker)
                y = time.perf_counter()
                footprint = dict(
                    ordinary=ordinary.size(),
                    structured=inside.size(),
                    identicalInputs=sum(s == v for s, v in zip(originals, context, strict=True)),
                    inputs=len(originals),
                    ordinaryBuildSeconds=x - t,
                    structureBuildSeconds=y - x,
                )
                study.write_once(out / "footprint.json", footprint)
                views = []
                for i, q in base.items():
                    query = q["question"]
                    h = time.perf_counter()
                    ids, w = worker.run("query", [query])[0]
                    token_ms = (time.perf_counter() - h) * 1000
                    t = time.perf_counter()
                    vec = dense.encode([query], cache=False)[0]
                    direct = e.flat_index.scores(query, vec)
                    hybrid = rerank_scores(direct)
                    hyb_ms = (time.perf_counter() - t) * 1000
                    arms = {}
                    for method, db in [("sparse", ordinary), ("contextSparse", inside)]:
                        t = time.perf_counter()
                        score = db.scores(ids, w)
                        sparse_ms = (time.perf_counter() - t) * 1000
                        for suffix, v, additional in [
                            ("", score, 0),
                            ("Fusion", 0.55 * rerank_scores(score) + 0.45 * hybrid, hyb_ms),
                        ]:
                            for near in (False, True):
                                name = method + suffix + ("Near" if near else "")
                                t = time.perf_counter()
                                order = np.argsort(-v, kind="stable")
                                packet = e._pack(flat_groups(e, order[:40], near), 900)
                                elapsed = token_ms + sparse_ms + additional + (time.perf_counter() - t) * 1000
                                timings[name].append(elapsed)
                                arms[name] = packet
                    views.append(dict(id=i, question=query, arms=arms))
                study.write_once(out / "views.json", views)
            finally:
                e.close()
    finally:
        worker.close()
    coverage = ProofCoverage(geo)
    all_rows = []
    for q in views:
        i = q["id"]
        variants = {k: base[i][k] for k in d["arms"]} | q["arms"]
        all_rows.append(dict(id=i, arms={k: coverage.score(i, v) for k, v in variants.items()}))
    totals = {k: sum(v["arms"][k] is True for v in all_rows) for k in all_rows[0]["arms"]}
    study.write_once(
        out / "source-results.json",
        dict(
            totals=totals,
            scorable=sum(v["arms"]["flat"] is not None for v in all_rows),
            rows=all_rows,
            lookupMs={k: dict(mean=mean(t), median=median(t)) for k, t in timings.items()},
        ),
    )
    print(a.panel, totals, flush=True)


if __name__ == "__main__":
    main()
