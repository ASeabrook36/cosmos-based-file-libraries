"""Report all originally collected budgets and crossover in official source coverage across the four agencies."""

import gzip
import json
from collections import Counter, defaultdict

from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import doc2dial_sections, study


def run():
    groups = defaultdict(list)
    inputs = {}
    for label, root in trial.SOURCES.items():
        for p in "AB":
            d = root / p
            source = d / "openings.json.gz"
            short = d / "short-controls.json"
            inputs[label + p] = [study.filehash(f) for f in (source, short)]
            proof = {r["id"]: r for r in study.read(d / "proof.json")}
            primary = json.loads(gzip.decompress(source.read_bytes()))
            controls = study.read(short)["rows"]
            config = defaultdict(dict)
            for r in [*primary, *controls]:
                if r["arm"] in trial.ARMS:
                    k = (r["id"], r["scope"], r["cap"])
                    assert r["arm"] not in config[k]
                    ref = proof[r["id"]]
                    actual = [(a, b) for name, a, b in r["ranges"] if name == ref["document"]]
                    has = doc2dial_sections.contains(ref["solution"], actual)
                    has_both = doc2dial_sections.contains(ref["solution"] + ref["condition"], actual)
                    if "solution" in r:
                        assert r["solution"] == has and r["solutionAndCondition"] == has_both
                    config[k][r["arm"]] = {"solution": has, "solutionAndCondition": has_both}
            for (_, scope, cap), v in config.items():
                assert set(v) == set(trial.ARMS)
                for name in (label, f"{label}/{p}", "all"):
                    groups[name, scope, cap].append(v)
    summary = []
    for (label, scope, cap), group in sorted(groups.items()):
        comparison = []
        for arm in trial.ARMS[:-1]:
            cc = Counter((bool(v[arm]["solution"]), bool(v["wholeSection"]["solution"])) for v in group)
            comparison.append(
                dict(
                    baseline=arm,
                    both=cc[True, True],
                    onlyBaseline=cc[True, False],
                    onlySections=cc[False, True],
                    neither=cc[False, False],
                    upperBoundIfRightReaderKnown=len(group) - cc[False, False],
                )
            )
        summary.append(
            dict(
                cohort=label,
                scope=scope,
                allowance=cap,
                n=len(group),
                complete={arm: sum(v[arm]["solution"] for v in group) for arm in trial.ARMS},
                originalConditionsAndAnswer={a: sum(v[a]["solutionAndCondition"] for v in group) for a in trial.ARMS},
                comparison=comparison,
            )
        )
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "budget-sensitivity.json",
        dict(
            method="Replay every original standard budget and scope. Primary solution numbers require all "
            "publisher-designated answer intervals. The hypothetical right-reader-known ceiling is the union of "
            "questions whose complete witness was exposed by either of two views. This counts no new evidence "
            "search or agent choice. Source only, no added model evaluations.",
            inputs=inputs,
            summary=summary,
        ),
    )
    for z in summary:
        if z["cohort"] in ("original", "new", "all") and z["scope"] == "library":
            print(z["cohort"], z["allowance"], z["complete"], flush=True)


if __name__ == "__main__":
    run()
