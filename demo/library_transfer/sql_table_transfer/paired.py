"""Quantify paired wins and losses per question and database after completing the native trial."""

from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import report as cost

from . import native


def metrics(rows, control, tier, seed):
    plans = {(r["id"], r["tier"]): r for r in rows if r["arm"] == "typed" and (r["tier"] == tier or tier == "both")}
    baseline = {(r["id"], r["tier"]): r for r in rows if r["arm"] == control and (r["tier"] == tier or tier == "both")}
    assert set(plans) == set(baseline)
    domains = {q["id"]: q["db"] for q in native.select()}
    cluster = defaultdict(list)
    wins = losses = 0
    for key, first in plans.items():
        other = baseline[key]
        delta = int(first["supported"]) - int(other["supported"])
        wins += delta > 0
        losses += delta < 0
        cluster[domains[key[0]]].append(delta)
    rng = np.random.default_rng(seed)
    blocks = list(cluster.values())
    draw = []
    for _ in range(3000):
        res = [v for j in rng.integers(0, len(blocks), size=len(blocks)) for v in blocks[j]]
        draw.append(mean(res))
    return dict(
        comparisons=len(plans),
        wins=wins,
        losses=losses,
        unchanged=len(plans) - wins - losses,
        meanPairedGain=(wins - losses) / len(plans),
        databaseClusterSensitivity=np.percentile(draw, [2.5, 97.5]).tolist(),
        databaseDeltas={k: dict(cases=len(v), net=sum(v)) for k, v in sorted(cluster.items())},
        meanSourceSaving=mean(baseline[k]["source"] - v["source"] for k, v in plans.items()),
        meanNativeSecondsExtra=mean(v["seconds"] - baseline[k]["seconds"] for k, v in plans.items()),
        meanProviderInputExtra=mean(v["providerInput"] - baseline[k]["providerInput"] for k, v in plans.items()),
    )


def run():
    root = native.OUT
    source = study.read(root / "results.json")
    rows = source["rows"]
    pairs = {
        tier + "/" + arm: metrics(rows, arm, tier, 9261)
        for tier in ("luna", "sol", "both")
        for arm in ("ordinary900", "ordinary5000")
    }
    decisions = study.read(root / "answers.json")
    arch = cost.archived(root)
    by = defaultdict(list)
    for r in decisions:
        if r["arm"] != "typed":
            continue
        pri = cost.usage(root, r["planReceipt"], arch)
        final = cost.usage(root, r["answerReceipt"], arch)
        by[r["tier"]].append(
            dict(
                planSeconds=pri["elapsedMs"] / 1000,
                answerSeconds=final["elapsedMs"] / 1000,
                localOperationMs=r["operationMs"],
                planProviderInput=pri["input_tokens"],
                finalProviderInput=final["input_tokens"],
                preview=r["previewTokens"],
                finalSource=r["sourceTokens"],
            )
        )
    clocks = {
        tier: {k: dict(mean=mean(z[k] for z in vs), median=median(z[k] for z in vs)) for k in vs[0]}
        for tier, vs in by.items()
    }
    study.write_once(
        root / "paired.json",
        dict(
            source=study.filehash(root / "results.json"),
            paired=pairs,
            stageCosts=clocks,
            sensitivity="Resample original databases with replacement, keeping all questions and both tiers together for the combined comparison. These intervals describe this selected known-table task only.",
        ),
    )
    print(pairs["both/ordinary5000"])


if __name__ == "__main__":
    run()
