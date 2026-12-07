"""Pair the scoped and unscoped native answers by question and model, retaining source clusters."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np


def read(path):
    return json.loads(path.read_text())


def key(row):
    return row["tier"], row["id"], row["arm"]


def clustered_interval(items):
    """Percentile bootstrap over documents within the published source-family strata."""
    groups = defaultdict(lambda: defaultdict(list))
    for domain, doc, v in items:
        groups[domain][doc].append(v)
    rng = np.random.default_rng(20261206)
    sums = np.zeros(5000)
    counts = np.zeros(5000)
    for docs in groups.values():
        values = list(docs.values())
        draw = rng.integers(len(values), size=(len(sums), len(values)))
        sums += np.array([sum(ls) for ls in values])[draw].sum(axis=1)
        counts += np.array([len(ls) for ls in values])[draw].sum(axis=1)
    ci = np.percentile(100 * sums / counts, [2.5, 97.5])
    return [round(float(v), 2) for v in ci]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    a = cli.parse_args()
    versions = {}
    for v, stage in [("previous", "external-a"), ("scoped", "scoped-a")]:
        grades = {key(r): r for r in read(a.root / stage / "reviews.json")["rows"]}
        answers = {key(r): r for r in read(a.root / stage / "answers.json")}
        assert len(grades) == len(answers) == 288
        versions[v] = {k: (grades[k], ans) for k, ans in answers.items()}
    exp = read(a.root / "scoped-a-exposure.json")
    meta = {r["id"]: r for r in exp["rows"] if r["arm"] == "flat"}
    tiers = sorted(set(k[0] for k in versions["scoped"]))
    output = {}
    for cohort in ["all", "sensitivity"]:
        valid = {qid for qid, r in meta.items() if cohort == "all" or r["auditSensitivity"]}
        metrics = {}
        by_arm = {}
        for arm in ["flat", "nearby", "structure"]:
            by_arm[arm] = {}
            for tier in tiers:
                new = []
                old = []
                wins = []
                losses = []
                items = []
                for qid in sorted(valid):
                    k = (tier, qid, arm)
                    og, oa = versions["previous"][k]
                    ng, na = versions["scoped"][k]
                    new.append((ng, na))
                    old.append((og, oa))
                    delta = int(ng["supported"]) - int(og["supported"])
                    by_arm[arm][tier, qid] = delta
                    if delta > 0:
                        wins.append(qid)
                    if delta < 0:
                        losses.append(qid)
                    items.append((meta[qid]["genre"], meta[qid]["scopedDocument"], delta))

                def scores(rr):
                    return dict(
                        n=len(rr),
                        fullySupported=sum(g["supported"] for g, _ in rr),
                        correct=sum(g["correct"] for g, _ in rr),
                        meanInputOutputTokens=mean(
                            z["usage"]["input_tokens"] + z["usage"]["output_tokens"] for _, z in rr
                        ),
                        medianAnswerMs=median(z["elapsedMs"] for _, z in rr),
                    )

                metrics[tier + "/" + arm] = dict(
                    scoped=scores(new),
                    previous=scores(old),
                    scopedWins=wins,
                    scopedLosses=losses,
                    improvementPP=100 * (len(wins) - len(losses)) / len(valid),
                    cluster95Pct=clustered_interval(items),
                )
        interaction = {}
        for base in ("flat", "nearby"):
            for group in [*tiers, "pooled"]:
                selected = tiers if group == "pooled" else [group]
                values = [
                    (meta[q]["genre"], meta[q]["scopedDocument"], by_arm["structure"][t, q] - by_arm[base][t, q])
                    for t in selected
                    for q in sorted(valid)
                ]
                interaction[group + "/structure-minus-" + base] = dict(
                    changeInStructureAdvantagePP=100 * mean(s for _, _, s in values),
                    cluster95Pct=clustered_interval(values),
                )
        output[cohort] = dict(questions=len(valid), metrics=metrics, interactions=interaction)
    (a.root / "scoped-a-model-comparison.json").write_text(json.dumps(output, indent=2) + "\n")
    for arm, row in output["all"]["metrics"].items():
        print(
            arm,
            row["previous"]["fullySupported"],
            row["scoped"]["fullySupported"],
            len(row["scopedWins"]),
            len(row["scopedLosses"]),
        )
    print("Interaction estimates", output["all"]["interactions"])


if __name__ == "__main__":
    main()
