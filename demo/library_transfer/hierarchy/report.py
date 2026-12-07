"""Report paired source coverage by original file, alongside the separate native answer endpoint."""

import argparse
from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study

from . import trial


def paired(pairs):
    by = defaultdict(list)
    for cluster, a, b in pairs:
        by[cluster].append(int(a) - int(b))
    if not by:
        return None
    values = np.array([(sum(v), len(v)) for v in by.values()])
    rng = np.random.default_rng(6784211)
    samples = values[rng.integers(len(values), size=(6000, len(values)))].sum(axis=1)
    return dict(
        n=len(pairs),
        groups=len(by),
        wins=sum(a and not b for _, a, b in pairs),
        losses=sum(b and not a for _, a, b in pairs),
        deltaPP=100 * values[:, 0].sum() / values[:, 1].sum(),
        interval95PP=(100 * np.quantile(samples[:, 0] / samples[:, 1], [0.025, 0.975])).tolist(),
    )


def source():
    groups = defaultdict(dict)
    keys = {}
    origin = {}
    for panel in trial.PANELS:
        dest = trial.OUT / panel / "source-scores.json"
        record = study.read(dest)
        keys[panel] = study.filehash(dest)
        if panel in ("U1", "U2"):
            fixture = trial.PANELS[panel]
            for q in study.read(fixture / "candidates.json"):
                if q.get("sourceDocument"):
                    origin[panel, q["id"]] = study.filehash(fixture / "corpus" / q["sourceDocument"])
        for r in record["rows"]:
            groups[panel, r["id"]][r["armCap"]] = r
    results = {}
    for name, selected in [("all", list(groups)), ("standalone", [k for k in groups if k[0] in ("U1", "U2")])] + [
        (panel, [k for k in groups if k[0] == panel]) for panel in trial.PANELS
    ]:
        cohorts = {}
        for cap in (900, 5500):

            def cell(k, arm, cap=cap):
                return groups[k][arm + "/" + str(cap)]

            for label, subset in [
                ("all", selected),
                ("long-proof-file", [k for k in selected if cell(k, "fixed500")["anyProofFileOver5000"]]),
                ("nested-proof-file", [k for k in selected if cell(k, "fixed500")["anyProofFileNested"]]),
            ]:
                result = {}
                for arm in trial.reader.ARMS:
                    values = [cell(k, arm) for k in subset]
                    if not values:
                        continue
                    scorable = [k for k in subset if cell(k, arm)["proof"] is not None]
                    result[arm] = dict(
                        questions=len(values),
                        scorable=len(scorable),
                        complete=sum(cell(k, arm)["proof"] for k in scorable),
                        meanTokens=mean(z["tokens"] for z in values),
                        medianMs=median(z["queryMs"] for z in values),
                        comparisons={
                            base: paired(
                                [(origin.get(k, k), cell(k, arm)["proof"], cell(k, base)["proof"]) for k in scorable]
                            )
                            for base in ["fixed500", "near500", "direct5000", "near190", "neutralParent"]
                            if base != arm
                        },
                    )
                cohorts[f"{cap}/{label}"] = result
        results[name] = cohorts
    study.write_once(
        trial.OUT / "source-comparison.json",
        dict(
            inputHashes=keys,
            uncertainty=(
                "Resample original source hashes on U1/U2. Authored panels resample questions. "
                "All generalization statements must also inspect separate panels."
            ),
            results=results,
        ),
    )
    for cohort in ("900/all", "5500/all", "5500/long-proof-file"):
        print(cohort, {arm: values["complete"] for arm, values in results["standalone"][cohort].items()})


def native():
    groups = defaultdict(dict)
    sources = {}
    for panel in ("U1", "U2"):
        root = study.root_for("hierarchy-5500-" + panel.lower())
        design, _ = study.verify_seal(root)
        fixture = study.ROOT / design["fixture"]
        reviews = study.read(root / "reviews.json")
        assert reviews["answersSHA256"] == study.filehash(root / "answers.json")
        answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(root / "answers.json")}
        origins = {
            a["id"]: study.filehash(fixture / "corpus" / a["sourceDocument"])
            for a in study.read(fixture / "candidates.json")
            if a.get("sourceDocument")
        }
        for r in reviews["rows"]:
            k = (panel, r["tier"], r["id"])
            a = answers[r["tier"], r["id"], r["arm"]]
            sources[k] = origins[r["id"]]
            groups[k][r["arm"]] = dict(
                supported=r["supported"],
                correct=r["correct"],
                tokens=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                elapsed=a["elapsedMs"] / 1000,
            )
    result = {}
    for group in ("all", "luna", "sol", "U1", "U2"):
        keys = [k for k in groups if group == "all" or group in k[:2]]
        result[group] = {}
        for arm in groups[keys[0]]:
            vals = [groups[k][arm] for k in keys]
            result[group][arm] = dict(
                n=len(vals),
                supported=sum(v["supported"] for v in vals),
                correct=sum(v["correct"] for v in vals),
                meanTokens=mean(v["tokens"] for v in vals),
                medianSeconds=median(v["elapsed"] for v in vals),
                comparisons={
                    base: paired(
                        [(sources[k], groups[k][arm]["supported"], groups[k][base]["supported"]) for k in keys]
                    )
                    for base in groups[keys[0]]
                    if base != arm
                },
            )
    study.write_once(trial.OUT / "native-comparison.json", result)
    print({k: v["supported"] for k, v in result["all"].items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("endpoint", choices=["source", "native"])
    args = cli.parse_args()
    (source if args.endpoint == "source" else native)()
