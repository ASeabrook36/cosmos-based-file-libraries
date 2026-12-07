"""Summarize complete support/cost receipts and join only a fully graded native comparison."""

import argparse
from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import planning, prepare
from demo.library_transfer.native_table_ops import report as native

from .run import OUT


def measurements():
    guard = study.read(OUT / "quota-guard.json")
    assert guard["grades"] == study.filehash(OUT / "grades.json")
    output = []
    arch = native.archived(OUT)
    allgrade = study.read(OUT / "grades.json")
    for f, g in allgrade["cases"].items():
        r = study.read(OUT / f)
        uid = r["id"]
        t = search.load(OUT / "openings" / (uid + ".json.gz"))
        co = native.usage(OUT, r["receipt"], arch)
        local = t["rankMs"] + t["renderMs"]
        output.append(
            dict(
                id=uid,
                tier=r["tier"],
                cohort=r["cohort"],
                panel=r["panel"],
                cap=5000,
                arm="wholeWhenFits",
                exact=g["exact"],
                supported=g["supported"],
                whole=t["whole"],
                sourceTokens=t["tokens"],
                promptTokens=r["measuredPromptTokens"],
                seconds=(co["elapsedMs"] + local) / 1000.0,
                localMs=local,
                abstain=r["decision"]["status"] != "answer",
                **co,
            )
        )
    assert len(output) == 64
    physical = {}
    for label in ("answer", "review"):
        counts = Counter()
        for p in (OUT / "sessions" / label).rglob("receipt.json"):
            name = str(p.parent.relative_to(OUT / "sessions"))
            counts.update(native.usage(OUT, name, arch))
            counts["sessions"] += 1
        physical[label] = dict(counts)
    return output, physical


def sums(rs):
    return dict(
        n=len(rs),
        exact=sum(r["exact"] for r in rs),
        supported=sum(r["supported"] for r in rs),
        source=mean(r["sourceTokens"] for r in rs),
        providerInput=mean(r["input_tokens"] for r in rs),
        cachedInput=mean(r["cached_input_tokens"] for r in rs),
        output=mean(r["output_tokens"] for r in rs),
        meanSeconds=mean(r["seconds"] for r in rs),
        medianSeconds=median(r["seconds"] for r in rs),
        minSource=min(r["sourceTokens"] for r in rs),
        maxSource=max(r["sourceTokens"] for r in rs),
    )


def paired(a, b, key):
    deltas = defaultdict(dict)
    win = loss = 0
    for left, right in zip(a, b, strict=True):
        assert (left["id"], left["tier"]) == (right["id"], right["tier"])
        diff = int(left[key]) - int(right[key])
        win += diff > 0
        loss += diff < 0
        by = deltas[left["panel"], left["cohort"]].setdefault(left["id"], [])
        by.append(diff)
    rng = np.random.default_rng(484336)
    draw = np.zeros(5000)
    for group in deltas.values():
        sums_ = np.array([sum(v) for v in group.values()])
        draw += rng.choice(sums_, (5000, len(sums_)), replace=True).sum(axis=1)
    return dict(
        wins=win,
        losses=loss,
        gainPercent=100 * (win - loss) / len(a),
        interval=np.quantile(100 * draw / len(a), [0.025, 0.975]).tolist(),
    )


def run(join=False):
    rows, physical = measurements()
    groups = defaultdict(list)
    for r in rows:
        for k in {r["tier"], r["panel"], r["cohort"], r["tier"] + "/" + r["cohort"], "all"}:
            groups[k].append(r)
    out = dict(
        grades=study.filehash(OUT / "grades.json"),
        guard=study.filehash(OUT / "quota-guard.json"),
        auditPhysical=physical,
        groups={k: sums(v) for k, v in sorted(groups.items())},
        cases=rows,
    )
    study.write_once(OUT / "results.json", out)
    print("Supplement", out["groups"]["all"], flush=True)
    if not join:
        return
    # No incomplete native comparisons. Require all 384 final native responses and their support grades.
    primary = prepare.OUT
    assert (primary / "final-grades.json").is_file() and (primary / "quota-guard.json").is_file()
    nr = native.load()
    assert len(nr) == 384 and all(r["supported"] is not None for r in nr)
    assert len(set(planning.inventory())) == 32

    def order(x):
        return (x["id"], x["tier"])

    compared = {}
    for tier in ("all", *study.native.MODELS):
        for name in ("ordinary", "visible", "full"):
            for cap in (160, 900):
                a = sorted((r for r in rows if tier == "all" or r["tier"] == tier), key=order)
                b = sorted(
                    (r for r in nr if r["cap"] == cap and r["arm"] == name and (tier == "all" or r["tier"] == tier)),
                    key=order,
                )
                compared[f"{tier}/{name}/{cap}"] = dict(
                    whole=sums(a),
                    primaryNative=sums(b),
                    wholeMinusPrimary={k: paired(a, b, k) for k in ("exact", "supported")},
                )
    study.write_once(
        OUT / "paired-to-native.json",
        dict(
            supplement=study.filehash(OUT / "results.json"),
            primary=study.filehash(primary / "final-grades.json"),
            groups=compared,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--join-complete-native", action="store_true")
    run(cli.parse_args().join_complete_native)
