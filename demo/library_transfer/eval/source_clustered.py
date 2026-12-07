"""Use original file identity for paired uncertainty and the prespecified standalone promotion decisions."""

import argparse
from collections import defaultdict
from statistics import mean

from demo.library_transfer import analysis

from . import study

FULL = ["flat", "nearby", "raw425_neighbor", "raw_multiscale"]


def calculate(stage):
    if stage.startswith("menu-core"):
        panel = stage.removeprefix("menu-core-")
        arms = ["ranked_with_notes", "multiscale_at_ranked_tokens"]
        contrasts = [(arms[0], a) for a in [arms[1], *FULL]]
    elif stage.startswith("reading-note"):
        panel = stage.removeprefix("reading-note-")
        arms = ["sameOriginal", "withNote"]
        contrasts = [("withNote", a) for a in ["sameOriginal", *FULL]] + [("sameOriginal", "flat")]
    else:
        panel = stage.removesuffix("-bundle")
        arms = ["bundle760", "bundle900"]
        contrasts = [(a, b) for a in arms for b in FULL]
    out = study.root_for(stage)
    design, packets = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    original_file = {r["id"]: r["sourceDocument"] for r in study.read(fixture / "candidates.json")}
    data = defaultdict(dict)
    digests = {}
    for loc, names in (
        (out, arms),
        (study.root_for(panel + "-base"), FULL[:3]),
        (study.root_for("raw-" + panel), FULL[3:]),
    ):
        _, views = study.verify_seal(loc)
        if not (loc / "reviews.json").exists():
            raise FileNotFoundError(loc / "reviews.json")
        for r in study.read(loc / "reviews.json")["rows"]:
            q, a = r["id"], r["arm"]
            if a in names:
                data[r["tier"], q][a] = {**r, "genre": views[q]["genre"], "tokens": views[q][a]["tokens"]}
        digests[loc.name] = study.filehash(loc / "reviews.json")
    assert all(set(v) == set(arms + FULL) for v in data.values())
    scopes = {"all": data}
    if stage.startswith("reading-note"):
        selected = {r["id"] for r in study.read(out / "matches.json") if r["match"] is not None}
        scopes["activated"] = {k: v for k, v in data.items() if k[1] in selected}
    intervals = {}
    for key, entries in scopes.items():
        for arm, base in contrasts:
            intervals[f"{key}/{arm}/{base}"] = analysis.paired(entries, base, arm, original_file)
    summary = {
        a: {
            "pooledSupported": sum(v[a]["supported"] for v in data.values()),
            "tierSupported": {
                t: sum(v[a]["supported"] for (tier, _), v in data.items() if tier == t) for t in study.native.MODELS
            },
            "meanTokens": mean(v[a]["tokens"] for v in data.values()),
        }
        for a in arms + FULL
    }
    result = {
        "stage": stage,
        "sourceFileMappingSHA256": study.filehash(fixture / "candidates.json"),
        "reviews": digests,
        "questions": len(packets),
        "originalQuestionSources": len({original_file[q] for q in packets}),
        "comparisons": intervals,
        "arms": summary,
    }
    study.write_once(out / "original-source-clustered.json", result)
    return result


def bundle_gate():
    stage = study.RECORDS / "bundle-u2-native-escalation.json"
    policy = study.read(stage)
    results = calculate("u1-bundle")
    summaries = results["arms"]
    best = max(summaries[a]["pooledSupported"] for a in policy["ordinaryArms"])
    bs = [b for b in policy["ordinaryArms"] if summaries[b]["pooledSupported"] == best]
    comparisons = {}
    passes = {}
    for route in ("accuracyRoute", "efficiencyRoute"):
        rule = policy[route]
        a = rule["arm"]
        for b in bs:
            delta = results["comparisons"][f"all/{a}/{b}"]
            tiers = {
                t: summaries[a]["tierSupported"][t] - summaries[b]["tierSupported"][t] for t in study.native.MODELS
            }
            saved = 1 - summaries[a]["meanTokens"] / summaries[b]["meanTokens"]
            test = (
                delta["gainPP"] >= rule["minimumPooledGainPP"]
                and min(tiers.values()) >= rule["minimumPerTierChangedAnswers"]
            )
            if route == "efficiencyRoute":
                test = test and saved >= rule["minimumMeanSourceTokenSavingsFraction"]
            comparisons[f"{a}/{b}"] = {
                "gainPP": delta["gainPP"],
                "tierChangedAnswers": tiers,
                "sourceTokenSavingsFraction": saved,
                "sourceCluster95PP": delta["pairedClusterBootstrap95PP"],
                "passes": test,
            }
        passes[route] = all(comparisons[f"{a}/{b}"]["passes"] for b in bs)
    result = {
        "policySHA256": study.filehash(stage),
        "sourceClusteredSHA256": study.filehash(study.root_for("u1-bundle") / "original-source-clustered.json"),
        "comparisons": comparisons,
        "routes": passes,
        "eligible": any(passes.values()),
    }
    study.write_once(study.RECORDS / "bundle-u2-native-decision.json", result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("menu-core-u1", "reading-note-u1", "u1-bundle", "u2-bundle"))
    args = cli.parse_args()
    calculate(args.stage)
    if args.stage == "u1-bundle":
        print(bundle_gate())
