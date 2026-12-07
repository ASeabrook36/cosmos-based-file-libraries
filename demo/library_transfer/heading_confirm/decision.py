"""Compare the prespecified flat-plus-path reader with the strongest ordinary reader in every resample."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from demo.library_transfer.eval import study

from .native import ARMS, OUT

CANDIDATE = "flat190-path"
CONTROLS = tuple(ARMS[:2])
SEED = 247113


def freeze():
    study.verify_seal(OUT)
    lock = OUT / "decision-lock.json"
    if not lock.exists():
        assert not (OUT / "answers.json").exists() and not (OUT / "reviews.json").exists()
    study.write_once(
        lock,
        dict(
            candidate=CANDIDATE,
            controls=list(CONTROLS),
            secondary="near190-path",
            primaryCohort="natural",
            unchangedUpstream=study.filehash(OUT / "freeze.json"),
            implementation=study.filehash(Path(__file__)),
            seed=SEED,
            threshold="At least +5 percentage points in fully supported answers; lower bound above zero "
            "after reselecting the better ordinary control in each paired draw. Positive on both "
            "models and both panels. Natural questions only. Report factual correctness, time, tokens.",
        ),
    )


def compare(cases, n=20000):
    """Rows have shape [question, model, reader]; each question has disjoint source articles."""
    observed = np.concatenate(cases).mean(axis=(0, 1))
    change = observed[2] - max(observed[:2])
    rng = np.random.default_rng(SEED)
    pooled = sum(panel[rng.integers(0, len(panel), (n, len(panel)))].sum(axis=(1, 2)) for panel in cases)
    diff = (pooled[:, 2] - pooled[:, :2].max(axis=1)) / sum(p.size // 3 for p in cases)
    return dict(
        rates=observed.tolist(),
        changePP=float(change * 100),
        paired95ReselectBestPP=(100 * np.quantile(diff, [0.025, 0.975])).tolist(),
    )


def summarize():
    freeze()
    metadata = study.read(OUT / "metadata.json")
    votes = {(v["id"], v["tier"], v["arm"]): v for v in study.read(OUT / "reviews.json")["rows"]}
    failures = {(a["id"], a["tier"], a["arm"]) for a in study.read(OUT / "answers.json") if a["failed"]}
    results = defaultdict(dict)
    arms = (*CONTROLS, CANDIDATE)
    for cohort in ("natural", "section_context"):
        for measure in ("supported", "correct"):
            data = []
            for panel in "AB":
                ids = sorted(k for k, m in metadata.items() if m["panel"] == panel and m["cohort"] == cohort)
                data.append(
                    np.asarray(
                        [
                            [
                                [int(votes[q, t, a][measure] and (q, t, a) not in failures) for a in arms]
                                for t in study.native.MODELS
                            ]
                            for q in ids
                        ]
                    )
                )
            results[cohort][measure] = compare(data)
            results[cohort][measure]["byPanelPP"] = {
                k: compare([arr])["changePP"] for k, arr in zip("AB", data, strict=True)
            }
            results[cohort][measure]["byTierPP"] = {
                t: compare([a[:, i : i + 1] for a in data])["changePP"] for i, t in enumerate(study.native.MODELS)
            }
    primary = results["natural"]["supported"]
    primary["clearsSupportThreshold"] = bool(
        primary["changePP"] >= 5
        and primary["paired95ReselectBestPP"][0] > 0
        and min(primary["byPanelPP"].values()) > 0
        and min(primary["byTierPP"].values()) > 0
    )
    study.write_once(
        OUT / "decision.json",
        dict(
            arms=arms if isinstance(arms, list) else list(arms),
            metrics=results,
            design=study.filehash(OUT / "decision-lock.json"),
            reviewed=study.filehash(OUT / "reviews.json"),
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--freeze", action="store_true")
    if cli.parse_args().freeze:
        freeze()
    else:
        summarize()
