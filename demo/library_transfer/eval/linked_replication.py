"""Join sealed Wikipedia trials, including the fixed, source-only title eligibility rule."""

import argparse
from collections import defaultdict
from pathlib import Path

import study
from interactive_transfer_report import metrics, source_clusters
from paired_resource_costs import estimate

from demo.library_transfer.analysis import paired


def panel(stage, reach):
    folder = study.root_for(stage)
    design, packets = study.verify_seal(folder)
    reviews = study.read(folder / "reviews.json")
    assert reviews["answersSHA256"] == study.filehash(folder / "answers.json")
    grades = {(r["tier"], r["id"], r["arm"]): r for r in reviews["rows"]}
    fixture = study.ROOT / design["fixture"]
    gold = study.read(fixture / "gold.json")
    clusters = source_clusters(gold, fixture)
    choices = study.read(reach)["choices"]
    assert set(choices) == set(packets) == set(clusters)
    pairs = defaultdict(dict)
    for a in study.read(folder / "answers.json"):
        tier, qid, arm = a["tier"], a["id"], a["arm"]
        q = packets[qid]
        grade = grades[tier, qid, arm]
        ops = a.get("followups", [])
        pairs[tier, qid][arm] = dict(
            **{**a, "followupCalls": len(ops)},
            visible=q[arm]["tokens"] + sum(z["packet"]["tokens"] for z in ops),
            supported=grade["supported"],
            correct=grade["correct"],
            genre=q["genre"],
        )
    assert len(pairs) * len(design["arms"]) == len(grades)
    for (_, qid), cells in pairs.items():
        assert set(cells) == set(design["arms"])
        cells["eligible_link"] = cells[choices[qid]["route"]]
    return (
        pairs,
        clusters,
        {f: study.filehash(folder / f) for f in ("freeze.json", "answers.json", "reviews.json")}
        | {"gateSHA256": study.filehash(reach)},
    )


def report(pairs, clusters):
    arms = ["flat", "nearby", "named", "linked", "eligible_link"]
    genres = {q: a["flat"]["genre"] for (_, q), a in pairs.items()}
    comparisons = [(a, b) for a in arms[2:] for b in arms[:2]]
    comparisons.extend((a, "named") for a in arms[3:])
    return dict(
        questions=len(clusters),
        arms={a: metrics([m[a] for m in pairs.values()]) for a in arms},
        comparisons={f"{a} vs {b}": paired(pairs, b, a, clusters) for a, b in comparisons},
        resources={f"{a} vs {b}": estimate(pairs, clusters, genres, a, b) for a, b in comparisons},
    )


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--stages", nargs="+", required=True)
    cmd.add_argument("--out", type=Path, required=True)
    args = cmd.parse_args()
    results, pooled, sources, seals = {}, {}, {}, {}
    for stage in args.stages:
        root = study.root_for(stage).parent
        dataset = stage.removeprefix("interactive-")
        pairs, clusters, seals[stage] = panel(stage, root / "link-reach" / f"{dataset}.json")
        assert not set(pooled).intersection(pairs), "A repeated question would duplicate an episode"
        assert not set(sources.values()).intersection(clusters.values()), "Cross-panel source reuse"
        results[stage] = report(pairs, clusters)
        pooled.update(pairs)
        sources.update(clusters)
    study.write_once(
        args.out,
        dict(
            stages=args.stages,
            hashes=seals,
            panels=results,
            combined=report(pooled, sources),
            policy="Use the sealed source-only choice for the whole episode. Its calculation is retrospective.",
            timing="Shared native elapsed time excludes index creation and opening lookup.",
        ),
    )


if __name__ == "__main__":
    main()
