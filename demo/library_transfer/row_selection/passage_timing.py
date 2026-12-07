"""Measure repeated warm source calls, separately from indexing and from an agent producing a plan."""

import argparse
from collections import defaultdict
from contextlib import ExitStack, closing
from statistics import mean, median
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import LEXICAL_WEIGHT, tokens
from demo.library_transfer.sql_table_transfer import prepare as sql

from . import adapter, evaluate, passages


def run(full):
    sel, groups = passages.question_sets()
    path = passages.OUT / ("warm-hybrid.json" if full else "warm-bm25.json")
    if path.exists():
        return
    records = []
    grouped = defaultdict(list)
    rows = [(db, t, q) for (db, t), qs in groups.items() for q in qs]
    with ExitStack() as stack:
        cx = {}
        ix = {}
        vectors = {}
        encoder = stack.enter_context(DenseEncoder()) if full else None
        for db, t in groups:
            info = sel["databaseRevisions"][db]
            if db not in cx:
                cx[db] = stack.enter_context(closing(sql.connect(evaluate.database_path(db, info))))
            folder = passages.cache_path(db, t)
            ix[db, t] = stack.enter_context(closing(sql.connect(folder / "passages.sqlite")))
            if full:
                vectors[db, t] = np.load(folder / "full-vectors.npy", mmap_mode="r")
        for rep in range(4):
            # One discarded warm pass; after it all three measured repeats interleave sources, methods and queries.
            trials = [(db, t, q, mode) for db, t, q in rows for mode in ("flat", "near", "project")]
            trials.sort(key=lambda z: sql.digest(f"kaggle-warm-cost/{rep}/{z[2]['id']}/{z[3]}"))
            for db, t, q, mode in trials:
                tic = perf_counter()
                if mode == "project":
                    v = adapter.execute(cx[db], t, q["plan"], row_cap=32, token_cap=700)
                    cost = tokens(adapter.render_result(v))
                    supported = v["supported"]
                else:
                    score, order = passages.rank_lex(ix[db, t], q["question"])
                    if full:
                        vector = encoder.encode([q["question"]], cache=False)[0]
                        dense = np.argsort(-(vectors[db, t] @ vector), kind="stable")
                        score[dense] += (1 - LEXICAL_WEIGHT) / (12 + np.arange(len(dense)))
                        order = np.argsort(-score, kind="stable")
                    v = passages.pack(ix[db, t], t, order, 700, mode == "near")
                    cost = v["tokens"]
                    supported = True
                ms = (perf_counter() - tic) * 1000
                if rep:
                    records.append(dict(id=q["id"], method=mode, repeat=rep, ms=ms, tokens=cost, supported=supported))
                    grouped[mode].append(records[-1])
    statistics = {}
    for mode, rr in grouped.items():
        times = [r["ms"] for r in rr]
        successful = [r for r in rr if r["supported"]]
        statistics[mode] = dict(
            calls=len(rr),
            positiveOrEmpty=sum(r["supported"] for r in rr),
            p50MS=median(times),
            p95MS=float(np.quantile(times, 0.95)),
            meanTokensAll=mean(r["tokens"] for r in rr),
            meanTokensReturned=mean(r["tokens"] for r in successful),
        )
    study.write_once(
        path,
        dict(
            kind="full hybrid" if full else "BM25",
            controlPacketCap=700,
            originalProtocol=study.filehash(passages.OUT / "design.json"),
            summary=statistics,
            caveat="Shared local host, already indexed known table. Includes actual original rank and compact "
            "evidence rendering or bounded operation and receipt. Excludes agent planning, model generation, "
            "physical ingest, transport, account, external DB and Azure charges. Three randomized warmed "
            "repeats after a discarded pass; operation is supplied the oracle plan.",
            observations=records,
        ),
    )
    print(path, statistics, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--full", action="store_true")
    run(p.parse_args().full)
