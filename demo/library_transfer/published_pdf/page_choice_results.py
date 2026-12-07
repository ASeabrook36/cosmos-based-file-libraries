"""Score the frozen page choices using the actual two-model responses for each selected opening."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import ocr_control, page_choice, prepare, search


def stats(rows):
    times = [r["measuredFinalSeconds"] for r in rows if r["measuredFinalSeconds"] is not None]
    return dict(
        n=len(rows),
        correct=sum(r["correct"] for r in rows),
        fullySupported=sum(r["supported"] for r in rows),
        firstAttemptFullySupported=sum(r["firstAttemptSupported"] for r in rows),
        failed=sum(r["protocolFailure"] for r in rows),
        missingGrade=sum(r["missingGrade"] for r in rows),
        meanTokens=mean(r["meanEligibleTokens"] for r in rows),
        meanInput=mean(r["providerUsage"].get("input_tokens", 0) for r in rows),
        meanOutput=mean(r["providerUsage"].get("output_tokens", 0) for r in rows),
        successfulTimed=len(times),
        medianSuccessfulSeconds=median(times) if times else None,
        selected=dict(Counter(r["arm"] for r in rows)),
    )


def run(repaired):
    root = ocr_control.OUT if repaired else prepare.OUT
    policy = root / "adaptive-page"
    page_choice.freeze(repaired)
    selected = {r["id"]: r for r in study.read(policy / "choices.json")["rows"] if r["native"]}
    parent = root / "supported-answers.json"
    cases = defaultdict(dict)
    for r in study.read(parent)["rows"]:
        q, tier, arm = r["id"], r["tier"], r["arm"]
        assert selected[q]["file"] == r["document"] and selected[q]["panel"] == r["panel"]
        assert arm not in cases[tier, q]
        cases[tier, q][arm] = r
    assert len(cases) == 112 and len(selected) == 56
    for (_, q), arms in cases.items():
        assert set(arms) == set(search.ARMS)
        for p, arm in selected[q]["choices"].items():
            arms[p] = arms[arm]
    doc = {q: r["file"] for q, r in selected.items()}
    groups = {"all": cases}
    for panel in "AB":
        groups[panel] = {key: rs for key, rs in cases.items() if selected[key[1]]["panel"] == panel}
    for tier in study.native.MODELS:
        groups[tier] = {key: rs for key, rs in cases.items() if key[0] == tier}
    groups["file vs region changed"] = {
        key: rs for key, rs in cases.items() if rs["region"]["arm"] != rs["file"]["arm"]
    }
    out = {}
    for name, subset in groups.items():
        if not subset:
            continue
        arms = list(next(iter(subset.values())))
        out[name] = dict(
            outcomes={arm: stats([v[arm] for v in subset.values()]) for arm in arms},
            regionVs={arm: paired(subset, arm, "region", doc) for arm in arms if arm != "region"},
        )
    study.write_once(
        policy / "outcomes.json",
        dict(
            selection=study.filehash(policy / "choices.json"),
            parent=study.filehash(parent),
            interpretation="Same previously recorded model response wherever the chosen opening is identical. "
            "Token counts include rejected source-only attempts. Timing covers successful calls under shared load.",
            groups=out,
        ),
    )
    print(root.name, {a: x["fullySupported"] for a, x in out["all"]["outcomes"].items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ocr", action="store_true")
    run(cli.parse_args().ocr)
