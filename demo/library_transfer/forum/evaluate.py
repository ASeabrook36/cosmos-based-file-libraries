"""Score the frozen full-library rankings with the published relevant-file labels."""

import argparse
import json
import math
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.forum.index import DOMAINS, source


def evaluate(data, index, results, domain):
    root = results / domain
    seen = study.read(root / "rankings.json")
    seal = study.read(root / "design.json")
    tables, h = source(data, "examples", domain)
    assert seal["sourceQuestions"] == h and seal["questions"] == len(seen) == len(tables)
    assert seal["implementation"] == study.filehash(Path(__file__).with_name("search.py"))
    db = sqlite3.connect(index / domain / "passages.sqlite")
    files = dict(db.execute("SELECT pos,name FROM files"))
    db.close()
    available = set(files.values())
    labels = {q["id"]: set(q["gold_ids_long"]) for q in tables.select(["id", "gold_ids_long"]).to_pylist()}
    items = defaultdict(list)
    rows = []
    for r in seen:
        truth = labels[r["id"]]
        assert truth and truth <= available
        one = {}
        for k, v in r["arms"].items():
            rank = [files[i] for i in v["rankedFiles"]]
            dcg = sum(1 / math.log2(j + 2) for j, d in enumerate(rank) if d in truth)
            ideal = sum(1 / math.log2(2 + j) for j in range(min(10, len(truth))))
            visible = {files[s["d"]] for s in v["sources"]}
            one[k] = dict(
                ndcg10=dcg / ideal,
                top1=int(rank[0] in truth),
                top5=int(bool(set(rank[:5]) & truth)),
                budgetHit=int(bool(visible & truth)),
                budgetRecall=len(visible & truth) / len(truth),
                tokens=v["tokens"],
                lookupMs=v["retrievalMs"],
            )
            items[k].append(one[k])
        rows.append(dict(id=r["id"], facets=r["facets"], outcomes=one))
    summary = {
        k: {s: (median([x[s] for x in v]) if s == "lookupMs" else mean(x[s] for x in v)) for s in v[0]}
        for k, v in items.items()
    }
    rng = np.random.default_rng(54376)
    paired = {}
    for base in ("flat", "nearby", "facets", "parentMax"):
        vs = np.array([r["outcomes"]["parentAgreement"]["budgetHit"] - r["outcomes"][base]["budgetHit"] for r in rows])
        interval = np.quantile(vs[rng.integers(len(vs), size=(10000, len(vs)))].mean(1), [0.025, 0.975])
        paired[base] = dict(
            wins=int((vs > 0).sum()),
            losses=int((vs < 0).sum()),
            differencePP=float(100 * vs.mean()),
            questionIntervalPP=(interval * 100).tolist(),
        )
    return dict(
        domain=domain,
        questions=len(seen),
        sourceHash=seal["sourceLibrary"],
        rankingsSHA256=study.filehash(root / "rankings.json"),
        limits="Long-file relevance is a document discovery measure. A visible excerpt may still omit the answer.",
        summary=summary,
        paired=paired,
        rows=rows,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("data", "index", "results"):
        p.add_argument("--" + n, type=Path, required=True)
    p.add_argument("--domain", choices=DOMAINS, required=True)
    a = p.parse_args()
    out = evaluate(a.data, a.index, a.results, a.domain)
    study.write_once(a.results / a.domain / "relevance.json", out)
    print(a.domain, json.dumps(out["summary"]), flush=True)


if __name__ == "__main__":
    main()
