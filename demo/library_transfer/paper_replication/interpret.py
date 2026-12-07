"""Compare the discovery and disjoint confirmation effects, retaining source-quality and target alternatives."""

import json
from math import comb
from statistics import mean

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save
from demo.library_transfer.paper_overviews.select import OUT as PRIOR
from demo.library_transfer.paper_tree.score import interval

from .selection import OUT


def mcnemar(d):
    positives = d.count(1)
    negatives = d.count(-1)
    n = positives + negatives
    return 1 if not n else min(1, 2 * sum(comb(n, k) for k in range(min(positives, negatives) + 1)) / 2**n)


def report():
    valid = {r["id"] for r in json.loads((OUT / "source-audit" / "reviews.json").read_text()) if r["status"] == "valid"}
    rs = {p: json.loads((OUT / "results" / p / "source-scores.json").read_text()) for p in ("A", "B")}
    rs["A+B"] = rs["A"] + rs["B"]
    rs["discovery"] = json.loads((PRIOR / "hierarchy" / "scores.json").read_text())
    stats = []
    for label, g in rs.items():
        for subset, group in [("all", g), ("source audit valid", [r for r in g if r["id"] in valid])]:
            if not group:
                continue
            for mode in ["canonical"] if label == "discovery" else ["canonical", "any official"]:
                for cap in (900, 5500):
                    for arm in ["matchedSection", "paragraphMatchedSection", "fixed500", "fixed5000", "leafOnly"]:
                        if not all(f"{arm}/{cap}" in r["results"] for r in group):
                            continue
                        akey = f"authorSection/{cap}"
                        bkey = f"{arm}/{cap}"
                        if mode == "canonical":
                            pairs = [
                                (r["results"][akey]["highlights"], r["results"][bkey]["highlights"]) for r in group
                            ]
                        else:
                            pairs = [(r["anyHumanTarget"][akey], r["anyHumanTarget"][bkey]) for r in group]
                        pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
                        d = [int(a) - int(b) for a, b in pairs]
                        stats.append(
                            dict(
                                panel=label,
                                eligibility=subset,
                                reference=mode,
                                cap=cap,
                                control=arm,
                                n=len(d),
                                direct=sum(a for a, b in pairs),
                                ordinary=sum(b for a, b in pairs),
                                wins=d.count(1),
                                losses=d.count(-1),
                                pp=round(100 * mean(d), 2),
                                interval=interval(d),
                                exactTwoSidedPairedP=round(mcnemar(d), 5),
                            )
                        )
    save(OUT / "results" / "source-sensitivities.json", stats)
    md = [
        "# Does the source advantage transfer?",
        "The first 85 scientific papers motivated the prospective comparison. The two new sets use different papers "
        "and body fingerprints. They were frozen before the new source queries and graders ran. The paired exact "
        "test compares wins and losses in the same original paper. Paper-level bootstrap intervals and unadjusted "
        "two-sided exact probabilities are both shown. The discovery figures are descriptive and separate.",
        table(
            [
                "Panel",
                "Source set",
                "Reference",
                "Budget",
                "Control",
                "Section vs control / N",
                "Wins / losses",
                "Net pp [95%]",
                "Exact paired p",
            ],
            [
                [
                    r["panel"],
                    r["eligibility"],
                    r["reference"],
                    r["cap"],
                    r["control"],
                    f"{r['direct']} vs {r['ordinary']} / {r['n']}",
                    f"{r['wins']} / {r['losses']}",
                    f"{r['pp']} {r['interval']}",
                    r["exactTwoSidedPairedP"],
                ]
                for r in stats
                if r["panel"] in ("discovery", "A+B")
                and (r["cap"] == 900 or r["eligibility"] == "all" and r["reference"] == "canonical")
            ],
        ),
    ]
    (OUT / "results" / "source-sensitivities.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    report()
