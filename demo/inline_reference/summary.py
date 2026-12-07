"""Join evidence, answer grades, and paired operational measurements for both frozen libraries."""

import argparse
from collections import Counter, defaultdict

from demo.inline_reference.assess import paths
from demo.inline_reference.evaluate import ARMS, ROOT, delta
from demo.structure_visibility.run_trial import qc
from demo.structure_visibility.score_trial import canonical, digest, load

OUTPUT = ROOT / "records/local-inline-reference-comparison-20261204.json"


def paired_rows(transfer):
    panel = paths(transfer)
    trials, scores, grades = [load(panel[k]) for k in ("trial", "score", "answers")]
    fingerprint = digest(canonical(trials))
    assert scores["trialsSHA256"] == grades["trialSHA256"] == fingerprint
    routes = {r["id"]: r for r in load(panel["fixture"] / "evaluation/routes.json")["questions"]}
    pairs = defaultdict(dict)
    for r, s, g in zip(trials["trials"], scores["rows"], grades["rows"], strict=True):
        key = (r["id"], r["repeat"], r["arm"])
        assert all(key == (x["id"], x["repeat"], x["arm"]) for x in (s, g))
        pairs[key[:2]][key[2]] = {
            **s,
            "class": routes[key[0]]["class"],
            "correct": g["pass"],
            "supported": s["complete"] and g["pass"],
            "openingLocalMs": r["observations"][0]["localReadMs"],
            "openingTokens": r["observations"][0]["visibleTokens"],
        }
    return [(p["follow"], p["inline"]) for p in pairs.values() if p.keys() == set(ARMS)]


def cohort(pairs):
    metrics = {
        field: delta(pairs, lambda r, k=field: r[k])
        for field in [
            "followups",
            "modelDecisions",
            "sessionMs",
            "sessionTokens",
            "promptTokens",
            "viewTokens",
            "inputTokens",
            "outputTokens",
            "cachedInputTokens",
            "openingLocalMs",
            "openingTokens",
        ]
    }
    metrics["manualFollows"] = delta(pairs, lambda r: r["actions"].get("follow_reference", 0))
    success = {}
    for flag in ("complete", "correct", "supported"):
        counts = Counter((a[flag], b[flag]) for a, b in pairs)
        success[flag] = {
            "follow": sum(a[flag] for a, b in pairs),
            "inline": sum(b[flag] for a, b in pairs),
            "both": counts[True, True],
            "neither": counts[False, False],
            "followOnly": counts[True, False],
            "inlineOnly": counts[False, True],
        }
    both = [p for p in pairs if all(r["complete"] for r in p)]
    first = {}
    for field in [
        "elapsedMs",
        "step",
        "providerTokensToIssue",
        "providerTokensThroughProcessing",
        "viewTokensDelivered",
    ]:
        sample = [p for p in both if all(r["firstComplete"][field] is not None for r in p)]
        first[field] = delta(sample, lambda r, k=field: r["firstComplete"][k])
    return {
        "pairs": len(pairs),
        "accuracy": success,
        "wholeSessions": metrics,
        "bothCompleteTimeToEvidence": first,
        "atOpening": {
            arm: sum(bool(r["firstComplete"] and r["firstComplete"]["step"] == 0) for r in (p[i] for p in pairs))
            for i, arm in enumerate(ARMS)
        },
    }


def split(pairs):
    missing = [p for p in pairs if len(p[0]["history"][0]["covered"]) < p[0]["requiredClaims"]]
    complete = [p for p in pairs if len(p[0]["history"][0]["covered"]) == p[0]["requiredClaims"]]
    correct = [p for p in pairs if p[0]["supported"] and p[1]["supported"]]
    return {
        "all": cohort(pairs),
        "ordinaryOpeningIncomplete": cohort(missing),
        "ordinaryOpeningComplete": cohort(complete),
        "bothCorrectAndFullySupported": cohort(correct),
        "bothSessionsProtocolComplete": cohort([p for p in pairs if all(r["status"] == "completed" for r in p)]),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    cmd = cli.parse_args()
    primary, transfer = paired_rows(False), paired_rows(True)
    result = {
        k: split(sample)
        for k, sample in (("primary", primary), ("transfer", transfer), ("combined", primary + transfer))
    }
    if cmd.write:
        qc.save(OUTPUT, result)
    else:
        assert load(OUTPUT) == result
    for k, d in result.items():
        print(k, d["all"]["accuracy"], d["all"]["wholeSessions"]["sessionTokens"])
