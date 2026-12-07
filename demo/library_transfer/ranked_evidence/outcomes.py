"""Score every neutral ranking and compare with ordinary reranking under the same evidence budget."""

from collections import defaultdict
from statistics import mean

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare
from demo.library_transfer.mixed_relationships import evidence
from demo.library_transfer.mixed_relationships import search as mixed

from . import search


def run():
    assert all((search.OUT / p / "complete.json").exists() for p in "AB")
    groups = defaultdict(dict)
    origin = {}
    costs = {}
    seals = {}
    for p in "AB":
        root = mixed.ROOT / p
        base = search.OUT / p
        done = study.read(base / "complete.json")
        seals[p] = study.filehash(base / "complete.json")
        sources = outcomes.load(root / "whole-library/sources.json.gz")["texts"]
        key = {q["id"]: q for q in study.read(root / "eval/gold.json")}
        assert set(done["questions"]) == set(key)
        perf = []
        for uid, q in key.items():
            f = base / "questions" / (uid + ".json.gz")
            assert study.filehash(f) == done["questions"][uid]
            r = outcomes.load(f)
            assert uid == r["id"] and uid not in origin
            origin[uid] = q["sourceDocument"]
            perf.append(r)
            initial = outcomes.load(root / "whole-library" / (prepare.sha(uid)[:20] + ".json.gz"))["views"]
            for cap in (900, 1900):
                views = {a: r["views"][a + "/" + str(cap)] for a in search.METHODS}
                views.update({a: initial[a + "/" + str(cap)] for a in ("flat", "nearby", "guarded")})
                metrics = {a: evidence.assess(sources, q, v) for a, v in views.items()}
                if not metrics["flat"]["hasPublishedProof"]:
                    continue
                scored = {
                    a: dict(supported=m["fullProof"], genre=q["genre"], sourceTokens=m["sourceTokens"])
                    for a, m in metrics.items()
                }
                for g in [
                    "all",
                    p,
                    q["genre"],
                    "qualified" if r["eligible"] else "ordinary-only",
                    "link-enriched" if q["cohort"] == "linked" else "outside-link-enrichment",
                ]:
                    groups[str(cap) + "/" + g]["source", uid] = scored
        costs[p] = dict(
            queries=len(perf),
            qualified=sum(v["eligible"] for v in perf),
            meanDistinctPairsAcrossArms=mean(v["distinctInputPairs"] for v in perf),
            previouslyUncachedScores=sum(v["modelExamples"] for v in perf),
            totalUncachedScoreSeconds=sum(v["modelSeconds"] for v in perf),
            headingMapSeconds=done["buildHeadingMapSeconds"],
        )
    stats = {}
    for g, rows in groups.items():
        methods = {}
        for arm in [*search.METHODS, "flat", "nearby", "guarded"]:
            values = [r[arm] for r in rows.values()]
            methods[arm] = dict(
                n=len(values),
                fullProof=sum(v["supported"] for v in values),
                meanSourceTokens=mean(v["sourceTokens"] for v in values),
            )
        stats[g] = dict(
            methods=methods, pairedVs={a: paired(rows, a, "paired64", origin) for a in methods if a != "paired64"}
        )
    criterion = study.read(search.OUT / "promotion-lock.json")
    assert criterion["criteria"] == study.filehash(search.REVISION / "promotion.md")
    both_panels = {}
    for p in "AB":
        m = stats["900/" + p]["methods"]
        both_panels[p] = all(m["paired64"]["fullProof"] > m[a]["fullProof"] for a in ("flat64", "nearby64", "header64"))
    ordinary = stats["900/outside-link-enrichment"]["methods"]
    outside_gain = ordinary["paired64"]["fullProof"] - max(ordinary[a]["fullProof"] for a in ("flat64", "nearby64"))
    study.write_once(
        search.OUT / "source-results.json",
        dict(
            groups=stats,
            seals=seals,
            costs=costs,
            promotion=dict(
                eachPanel=both_panels,
                extraOutsideLinks=outside_gain,
                qualifies=all(both_panels.values()) and outside_gain >= 2,
            ),
            measure="Coverage of original published evidence. Budgets include every visible source label. "
            "A query has 64 nominal model input candidates per reranked method, with identical strings "
            "cached across methods. Model seconds sum only unique cold pair scoring under shared load.",
        ),
    )
    print(stats["900/all"]["methods"], flush=True)


if __name__ == "__main__":
    run()
