"""Apply the prospective 900-token promotion criteria and report paired, source-clustered uncertainty."""

from collections import defaultdict

import numpy as np

ORDINARY = ("flat190", "near190", "flat425", "near425")
CANDIDATE = "governing"
ABLATIONS = ("bodyOnly", "physical")
METRICS = ("contentComplete", "withContextComplete")


def paired(rows, metric):
    """Estimate the candidate gain against each reader and the maximum of the four ordinary controls.

    Resample clusters within their panel, keeping all methods together. A shared cluster spanning multiple
    panels, if present, must be drawn jointly and is pooled in its own panel-set stratum. Re-select the best
    pooled ordinary control on every bootstrap draw for the strongest-ordinary interval.
    """
    if not rows:
        return {"n": 0, "methods": {}, "versus": {}}
    methods = sorted(rows[0]["conditions"])
    for r in rows:
        if sorted(r["conditions"]) != methods:
            raise ValueError("Missing member of a paired method comparison")
    if not set(ORDINARY) | {CANDIDATE} <= set(methods):
        raise ValueError("Missing candidate or prespecified ordinary control")
    candidates = methods.index(CANDIDATE)
    ordinary = [methods.index(a) for a in ORDINARY]
    usable = []
    for r in rows:
        vals = [r["conditions"][a][metric] for a in methods]
        if any(v is None for v in vals):
            if not all(v is None for v in vals):
                raise ValueError("Denominator must be method-independent")
            continue
        usable.append((r, np.asarray(vals, dtype=int)))
    if not usable:
        return {"n": 0, "unscored": len(rows), "methods": {}, "versus": {}}
    data = np.asarray([v for _, v in usable])
    source = defaultdict(list)
    for j, (r, _) in enumerate(usable):
        source[r["cluster"]].append(j)
    strata = defaultdict(list)
    for key, indices in source.items():
        panels = tuple(sorted({usable[i][0]["panel"] for i in indices}))
        strata[panels].append((key, indices))
    rng = np.random.default_rng(781229)
    draws = 10000
    sums = np.zeros((draws, len(methods)), dtype=np.int64)
    sizes = np.zeros(draws, dtype=np.int64)
    for group in sorted(strata):
        groups = [idx for _, idx in sorted(strata[group], key=lambda v: str(v[0]))]
        counts = np.asarray([len(idx) for idx in groups])
        values = np.asarray([data[idx].sum(axis=0) for idx in groups])
        picks = rng.integers(len(groups), size=(draws, len(groups)))
        sizes += counts[picks].sum(axis=1)
        sums += values[picks].sum(axis=1)
    n = len(usable)
    counts = data.sum(axis=0)
    results = dict(
        n=n,
        unscored=len(rows) - n,
        sourceClusters=len(source),
        crossPanelClusters=sum(len(v) for k, v in strata.items() if len(k) > 1),
        methods={a: int(counts[j]) for j, a in enumerate(methods)},
        versus={},
    )
    for j, a in enumerate(methods):
        if a == CANDIDATE:
            continue
        differences = data[:, candidates] - data[:, j]
        sim = 100 * (sums[:, candidates] - sums[:, j]) / sizes
        results["versus"][a] = dict(
            gainPP=100 * float(differences.mean()),
            wins=int(sum(differences == 1)),
            losses=int(sum(differences == -1)),
            sourceCluster95PP=np.quantile(sim, [0.025, 0.975]).tolist(),
        )
    best = int(max(counts[ordinary]))
    relative = 100 * (sums[:, candidates] - sums[:, ordinary].max(axis=1)) / sizes
    results["bestOrdinary"] = {
        "methods": [a for a in ORDINARY if results["methods"][a] == best],
        "count": best,
        "gainPP": 100 * (int(counts[candidates]) - best) / n,
        "reselectBestControlSourceCluster95PP": np.quantile(relative, [0.025, 0.975]).tolist(),
    }
    return results


def promotion(aggregation, cap, *, check_sizes=True):
    """Report 900-token prospective gates unchanged; other caps are diagnostic only."""
    cases = {}
    for entry in aggregation["cases"]:
        key = (entry["panel"], entry["id"])
        r = cases.setdefault(
            key,
            dict(
                panel=entry["panel"],
                cluster=entry["cluster"],
                cohort=entry["cohort"],
                nei=entry["assessment"]["nei"],
                types=entry["assessment"]["allContentTypes"],
                conditions={},
            ),
        )
        if r["cluster"] != entry["cluster"] or r["types"] != entry["assessment"]["allContentTypes"]:
            raise ValueError("Mismatched source or type across paired methods")
        if entry["method"] in r["conditions"]:
            raise ValueError("Duplicate scored packet")
        r["conditions"][entry["method"]] = entry["assessment"]
    slices = defaultdict(list)
    for r in cases.values():
        group = r["cohort"]
        for label in {group, group + "/" + r["panel"]}:
            slices[label].append(r)
        if group == "natural":
            types = r["types"]
            slices["natural/nei" if r["nei"] else "natural/binary"].append(r)
            slices["natural/shape/" + ("+".join(types) if types else "unannotated")].append(r)
            if types == ["sentence"]:
                slices["natural/sentence-only"].append(r)
            if "item" in types:
                slices["natural/any-list"].append(r)
            if any(t in types for t in ("cell", "header_cell", "table_caption")):
                slices["natural/any-table"].append(r)
    if check_sizes and any(len(slices[f"natural/{p}"]) != 96 for p in "AB"):
        raise ValueError("Prospective natural denominator must be 96 in each panel")
    comparisons = {name: {m: paired(subset, m) for m in METRICS} for name, subset in sorted(slices.items())}
    natural = comparisons["natural"]
    sentence = comparisons.get("natural/sentence-only", {}).get("withContextComplete", {})
    strict = "withContextComplete"
    eligible = all(comparisons[f"natural/{p}"][strict].get("n", 0) for p in "AB") and sentence.get("n", 0) > 0
    checks = {}
    if eligible:
        checks = {
            f"{p}StrictGreaterThanEveryOrdinary": comparisons[f"natural/{p}"][strict]["bestOrdinary"]["gainPP"] > 0
            for p in "AB"
        }
        full = natural[strict]
        # Integer arithmetic makes the five-point threshold exact.
        checks["pooledGainAtLeastFivePP"] = (
            100 * (full["methods"][CANDIDATE] - full["bestOrdinary"]["count"]) >= 5 * full["n"]
        )
        checks["pooledContentAtLeastBestOrdinary"] = natural["contentComplete"]["bestOrdinary"]["gainPP"] >= 0
        checks["naturalSentenceOnlyAtLeastBestOrdinary"] = sentence["bestOrdinary"]["gainPP"] >= 0
    return dict(
        cap=cap,
        comparisons=comparisons,
        checks=checks,
        qualifiesAtThisCap=bool(eligible and all(checks.values())),
        promote=bool(cap == 900 and eligible and all(checks.values())),
        designatedPrimary=(cap == 900),
        sourceOnly=True,
        bootstrapReplicates=10000,
        countsByCohort={k: len(v) for k, v in sorted(slices.items())},
    )
