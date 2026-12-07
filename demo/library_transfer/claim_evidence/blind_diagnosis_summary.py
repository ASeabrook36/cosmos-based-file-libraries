"""Describe paired verdict and support changes within the nine selected discordant source cases."""

from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.claim_evidence import blind_diagnosis as trial
from demo.library_transfer.eval import study


def run():
    freeze = study.read(trial.OUT / "plan.json")
    final = study.read(trial.OUT / "results.json")
    assert final["answers"] == study.filehash(trial.OUT / "answers.json")
    assert final["reviews"] == study.filehash(trial.OUT / "reviews.json")
    key = {r["card"]: r for r in study.read(trial.OUT / "key.json")}
    cards = {r["card"]: r for r in study.read(trial.OUT / "neutral-cards.json")}
    answers = {(r["card"], r["tier"]): r for r in study.read(trial.OUT / "answers.json")}
    reviews = study.read(trial.OUT / "reviews.json")
    grouped = defaultdict(dict)
    for r in reviews["rows"]:
        a = answers[r["card"], r["tier"]]
        c = cards[r["card"]]
        metadata = key[r["card"]]
        assert metadata["method"] == r["method"] and metadata["id"] == r["id"]
        grouped[r["id"], r["tier"]][r["method"]] = {
            **r,
            "answer": a["answer"],
            "quoteAudit": a["quoteAudit"],
            "timingSeconds": a["elapsedMs"] / 1000,
            "providerInput": a["usage"]["input_tokens"],
            "providerOutput": a["usage"]["output_tokens"],
            "fullProviderTokens": a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
            "sourceTokens": c["sourceTokens"],
            "claim": c["claim"],
            "physicalAttempts": a["physicalAttempts"],
            "condition": metadata["switched"],
        }
    assert len(grouped) == 18 and set(len(v) for v in grouped.values()) == {2}
    criteria = ("correct", "allQuotesResolve", "support", "coverage", "grounded", "fullySupported")
    slices = defaultdict(list)
    for (_, t), v in sorted(grouped.items()):
        for label in ("all", t, v["governing"]["condition"], v["governing"]["official"]):
            slices[label].append(v)
    summary = {}
    for label, ss in slices.items():
        measures = {}
        for m in criteria:
            changes = [int(r["governing"][m]) - int(r["flat190"][m]) for r in ss]
            measures[m] = dict(
                governing=sum(r["governing"][m] for r in ss),
                flat190=sum(r["flat190"][m] for r in ss),
                wins=changes.count(1),
                losses=changes.count(-1),
                ties=changes.count(0),
                n=len(ss),
            )
        resources = {}
        for arm in ("flat190", "governing"):
            items = [r[arm] for r in ss]
            times = [r["timingSeconds"] for r in items]
            resources[arm] = dict(
                meanInput=mean(r["providerInput"] for r in items),
                meanOutput=mean(r["providerOutput"] for r in items),
                meanFullTokens=mean(r["fullProviderTokens"] for r in items),
                meanShownTokens=mean(r["sourceTokens"] for r in items),
                medianSeconds=median(times),
                p95Seconds=float(np.quantile(times, 0.95)),
                meanSeconds=mean(times),
                attempts=sum(r["physicalAttempts"] for r in items),
            )
        summary[label] = dict(paired=measures, resources=resources)
    agreement = Counter()
    for row in reviews["rows"]:
        v = row["votes"]
        agreement["cards"] += 1
        agreement["twoInitialAgreeOnBothFlags"] += int(trial.flags(v[0]) == trial.flags(v[1]))
        agreement["adjudicated"] += int(len(v) == 3)
    study.write_once(
        trial.OUT / "paired.json",
        dict(
            conditionalSelection=freeze["sample"],
            inputs={f: study.filehash(trial.OUT / f) for f in ("results.json", "key.json", "neutral-cards.json")},
            summaries=summary,
            reviewAgreement=dict(agreement),
            cases=[dict(id=i, tier=t, arms=v) for (i, t), v in sorted(grouped.items())],
        ),
    )
    for label in ("all", "luna", "sol", "candidateGain", "candidateLoss"):
        print(label, summary[label]["paired"]["correct"], summary[label]["paired"]["fullySupported"], flush=True)


if __name__ == "__main__":
    run()
