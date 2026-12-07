"""Quantify paired differences in actual native model resources and latency under shared host load."""

import argparse
from collections import defaultdict

import numpy as np
import study
from interactive_transfer_report import source_clusters


def values(a):
    u = a["usage"]
    return np.array(
        [
            u["input_tokens"] + u["output_tokens"],
            u["input_tokens"] - u["cached_input_tokens"],
            a["followupCalls"],
            a["elapsedMs"] / 1000,
        ]
    )


def estimate(matches, cluster, genres, candidate, baseline):
    # Draw source-connected components within each genre; reuse the same draw for both models and all metrics.
    groups = defaultdict(dict)
    for (_, q), arms in matches.items():
        g = groups[genres[q]].setdefault(cluster[q], [[], []])
        g[0].append(values(arms[baseline]))
        g[1].append(values(arms[candidate]))
    rng = np.random.default_rng(6172026)
    all_base, all_candidate = [], []
    samples = np.zeros((10000, 2, 4))
    counts = np.zeros(10000)
    for clusters in groups.values():
        points = list(clusters.values())
        all_base.extend(v for base, _ in points for v in base)
        all_candidate.extend(v for _, cand in points for v in cand)
        totals = np.array([[np.sum(base, axis=0), np.sum(cand, axis=0)] for base, cand in points])
        n = np.array([len(base) for base, _ in points])
        draws = rng.integers(len(points), size=(len(samples), len(points)))
        samples += totals[draws].sum(axis=1)
        counts += n[draws].sum(axis=1)
    b = np.asarray(all_base)
    c = np.asarray(all_candidate)
    keys = ["fullProviderTokens", "uncachedInputTokens", "optionalReads", "nativeSeconds"]
    measurements = {}
    for j, name in enumerate(keys):
        delta = samples[:, 1, j] - samples[:, 0, j]
        pct = np.divide(100 * delta, samples[:, 0, j], out=np.full_like(delta, np.nan), where=samples[:, 0, j] != 0)
        measurements[name] = dict(
            meanDifference=float(np.mean(c[:, j] - b[:, j])),
            medianWithinPairDifference=float(np.median(c[:, j] - b[:, j])),
            sourceCluster95Difference=np.quantile(delta / counts, [0.025, 0.975]).tolist(),
            totalPercentDifference=float(100 * (np.sum(c[:, j]) / np.sum(b[:, j]) - 1)) if np.sum(b[:, j]) else None,
            sourceCluster95Percent=np.nanquantile(pct, [0.025, 0.975]).tolist() if np.isfinite(pct).any() else None,
        )
    return dict(n=len(b), sourceGroupsByFamily={g: len(d) for g, d in groups.items()}, measurements=measurements)


def run(stage):
    out = study.root_for(stage)
    design, qs = study.verify_seal(out)
    fixture = study.ROOT / design["fixture"]
    cluster = source_clusters(study.read(fixture / "gold.json"), fixture)
    genres = {qid: q["genre"] for qid, q in qs.items()}
    matches = defaultdict(dict)
    for a in study.read(out / "answers.json"):
        matches[a["tier"], a["id"]][a["arm"]] = a
    assert all(set(pair) == set(design["arms"]) for pair in matches.values())
    arms = design["arms"]
    comparisons = {
        f"{candidate} vs {base}": estimate(matches, cluster, genres, candidate, base)
        for candidate in arms
        if candidate not in {"flat", "nearby"}
        for base in (["flat", "nearby", "named"] if candidate == "linked" else ["flat", "nearby"])
    }
    study.write_once(
        out / "paired-resource-costs.json",
        dict(
            stage=stage,
            freezeSHA256=study.filehash(out / "freeze.json"),
            answersSHA256=study.filehash(out / "answers.json"),
            comparisons=comparisons,
            controlReceiptStage=design.get("reusedStage"),
            randomSeed=6172026,
            bootstrapSamples=10000,
            timing=(
                "Native answer elapsed seconds include optional tools. Shared host and inference provider add "
                "noise. When controlReceiptStage is populated controls were captured earlier. Timing excludes "
                "indexing and opening."
            ),
            interpretation="Draws preserve both models for each question and group shared source documents. "
            "Intervals condition on the sampled genres; genres with only one source group cannot "
            "contribute within-genre uncertainty.",
        ),
    )
    for k, d in comparisons.items():
        print(
            k,
            {
                m: (round(v["totalPercentDifference"], 1), [round(x, 1) for x in v["sourceCluster95Percent"]])
                for m, v in d["measurements"].items()
                if v["totalPercentDifference"] is not None
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", required=True)
    run(p.parse_args().stage)
