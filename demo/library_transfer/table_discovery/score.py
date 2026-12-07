"""Score source-file identification after both complete blind ranking manifests exist."""

from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study

from . import search


def compare(rows, method, control):
    a = np.array([int(r["ranks"][method] == 1) - int(r["ranks"][control] == 1) for r in rows])
    draws = np.random.default_rng(341070).choice(a, (6000, len(a)), replace=True).mean(axis=1) * 100
    return dict(
        wins=int((a == 1).sum()),
        losses=int((a == -1).sum()),
        deltaPP=100 * float(a.mean()),
        paired95PP=np.quantile(draws, [0.025, 0.975]).tolist(),
    )


def run():
    assert all((search.OUT / p / "ranks.json").is_file() for p in "AB")
    rows = []
    resources = {}
    for p in "AB":
        source, dest = search.POOL / p, search.OUT / p
        ranks = study.read(dest / "ranks.json")
        assert ranks["code"] == study.filehash(dest / "reader-lock.json")
        inputs = study.read(dest / "reader-lock.json")["inputs"]
        assert all(study.filehash(study.ROOT / k) == h for k, h in inputs.items())
        available = {d["document"] for d in study.read(source / "documents.json")}
        questions = {q["id"]: q for q in study.read(source / "questions.json")}
        resources[p] = {k: v for k, v in ranks.items() if k != "rows"}
        for ranking in ranks["rows"]:
            q = questions[ranking["id"]]
            doc = q["document"]
            assert all(set(order) == available and len(order) == len(available) for order in ranking["orders"].values())
            rows.append(
                dict(
                    id=q["id"],
                    panel=p,
                    cohort=q["cohort"],
                    doc=doc,
                    ranks={k: order.index(doc) + 1 for k, order in ranking["orders"].items()},
                    ms=ranking["ms"],
                    matchedDocs=ranking["matchedDocs"],
                )
            )
    assert len(rows) == len({r["doc"] for r in rows}) == 144
    metrics = {}
    for panel in ("both", "A", "B"):
        for cohort in ("all", "natural", "quantity_wording"):
            ss = [
                r
                for r in rows
                if (panel == "both" or r["panel"] == panel) and (cohort == "all" or r["cohort"] == cohort)
            ]
            stats = {}
            for k in rows[0]["ranks"]:
                values = [r["ranks"][k] for r in ss]
                stats[k] = dict(
                    n=len(ss),
                    top1=values.count(1),
                    top3=sum(v <= 3 for v in values),
                    top5=sum(v <= 5 for v in values),
                    mrr=mean(1 / v for v in values),
                    medianRank=median(values),
                    medianMs=median(r["ms"][k] for r in ss) if k in ss[0]["ms"] else None,
                )
            metrics[panel + "/" + cohort] = dict(
                scores=stats,
                paired={k: compare(ss, "linkedFields", k) for k in rows[0]["ranks"] if k != "linkedFields"},
            )
    study.write_once(search.OUT / "retrieval-scores.json", dict(metrics=metrics, resources=resources, rows=rows))
    for k, group in metrics.items():
        print(k, {m: (s["top1"], s["top3"]) for m, s in group["scores"].items()})
    return rows


if __name__ == "__main__":
    run()
