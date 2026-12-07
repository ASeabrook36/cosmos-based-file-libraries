"""Report exact physical-page retrieval, including source-family transfer and known-file sensitivity."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load

from . import prepare, rank, text_rank


def count(q, order, ids, docs):
    needs = set(q["pages"])
    locatable = q["answerable"] and q["validPageNumbers"] and bool(needs)
    result = {}
    for k in (1, 3, 5):
        chosen = [ids[i] for i in order[:k]]
        result[f"file{k}"] = any(docs[i] == q["file"] for i in chosen)
        if locatable:
            result[f"any{k}"] = bool(needs.intersection(chosen))
            result[f"all{k}"] = needs.issubset(chosen)
    return result


def paired(cases, metric, base, other):
    by_source = defaultdict(list)
    wins = losses = 0
    for q in cases:
        lhs = q["methods"][base].get(metric)
        if lhs is None:
            continue
        d = int(q["methods"][other][metric]) - int(lhs)
        wins += d > 0
        losses += d < 0
        by_source[q["file"]].append(d)
    if not by_source:
        return dict(n=0, wins=0, losses=0)
    ns = np.array([len(v) for v in by_source.values()])
    ss = np.array([sum(v) for v in by_source.values()])
    draw = np.random.default_rng(20261207).integers(len(ns), size=(5000, len(ns)))
    boot = 100 * ss[draw].sum(axis=1) / ns[draw].sum(axis=1)
    return dict(
        n=int(ns.sum()),
        sourceClusters=len(ns),
        wins=wins,
        losses=losses,
        gainPP=100 * (wins - losses) / int(ns.sum()),
        bootstrap95PP=np.quantile(boot, [0.025, 0.975]).tolist(),
    )


def summarize(cases):
    return dict(
        n=len(cases),
        answerableWithPages=sum("all1" in q["methods"]["passage"] for q in cases),
        methods={
            m: {
                k: sum(q["methods"][m].get(k, False) for q in cases)
                for k in ("file1", "file3", "file5", "any1", "any3", "any5", "all1", "all3", "all5")
            }
            for m in rank.METHODS
        },
        paired={
            m: {k: paired(cases, k, "passage", m) for k in ("file1", "all1", "all5")}
            for m in rank.METHODS
            if m != "passage"
        },
    )


def run(universe):
    dest = prepare.OUT / "rankings" / universe
    src = load(dest / "visual.json.gz")
    ids = src["ids"]
    pages = {
        r["id"]: r["file"] for c in text_rank.UNIVERSES[universe] for r in study.read(prepare.OUT / c / "pages.json")
    }
    refs = {
        q: r for c in text_rank.UNIVERSES[universe] for q, r in study.read(prepare.OUT / c / "references.json").items()
    }
    sets = {}
    for scope, results in src["rankings"].items():
        groups = defaultdict(list)
        for qid, methods in results.items():
            q = refs[qid]
            row = dict(id=qid, file=q["file"], methods={m: count(q, o, ids, pages) for m, o in methods.items()})
            for label in {"all", q["collection"], q["panel"], q["collection"] + "/" + q["panel"], q["family"]}:
                groups[label].append(row)
        sets[scope] = {k: summarize(v) for k, v in groups.items()}
    c = study.read(dest / "visual-cost.json")
    t = study.read(dest / "text-cost.json")
    rc = dict(
        pooledBytes=c["pooledBytes"],
        patchBytes=c["patchBytes"],
        sourceEncodeSeconds=c["sourceEncodeSeconds"],
        meanQueryImageEncoderMs=1000 * c["queryEncodeSeconds"] / len(refs),
        medianShortlistMs=median(x["shortlistMs"] for x in c["queries"]),
        medianVectorRankMs=median(x["totalVectorRankMs"] for x in c["queries"]),
        medianTextMs=median(x["encodeMs"] + x["passageRankMs"] for x in t["perQuery"]),
    )
    primary = sets["library"]["all"]["paired"]["maxsimHybrid"]["all5"]
    promote = (
        universe == "mixed"
        and primary["gainPP"] >= 5
        and all(sets["library"][s]["paired"]["maxsimHybrid"]["all5"]["gainPP"] >= 0 for s in ("scan", "pdf"))
    )
    study.write_once(
        dest / "outcomes.json",
        dict(
            universe=universe,
            scopeResults=sets,
            resource=rc,
            promotedBroad=promote,
            source=study.filehash(dest / "visual.json.gz"),
            protocol=study.filehash(Path(__file__).with_name("protocol.md")),
            limitation=(
                "Physical-page retrieval on original human questions. A correct location still needs answer grading. "
                "Known-file results use library-wide lexical statistics and rerank the pages within the supplied file."
            ),
        ),
    )
    print(universe, sets["library"]["all"]["methods"], primary, rc, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("universe", choices=text_rank.UNIVERSES)
    run(cli.parse_args().universe)
