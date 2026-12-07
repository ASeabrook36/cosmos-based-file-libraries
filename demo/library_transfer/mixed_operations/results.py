"""Paired model outcomes, source-choice errors and costs from the observed mixed-library episodes."""

from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study

from .reader import STATIC


def interval(rows, cluster_by_subject=False):
    rng = np.random.default_rng(913047)
    arms = [*STATIC, "readingTools", "sourceTools"]
    groups = defaultdict(lambda: defaultdict(list))
    for q, _tier, arm_map in rows:
        info = arm_map["sourceTools"]
        group = info["panel"], info["family"]
        cluster = info["subject"] if cluster_by_subject else q
        groups[group][cluster].append([int(arm_map[a]["supported"]) for a in arms] + [1])
    counts = np.zeros((12000, len(arms) + 1))
    for clusters in groups.values():
        v = np.array([np.sum(c, axis=0) for c in clusters.values()])
        counts += v[rng.integers(0, len(v), size=(len(counts), len(v)))].sum(axis=1)
    rates = counts[:, :-1] / counts[:, -1:]
    return {
        label: np.quantile(100 * d, [0.025, 0.975]).tolist()
        for label, d in [
            ("sourceVsBestOrdinary", rates[:, -1] - rates[:, : len(STATIC)].max(axis=1)),
            ("sourceVsReadingTools", rates[:, -1] - rates[:, -2]),
        ]
    }


def run():
    native = study.root_for("mixed-operations-native")
    _, packets = study.verify_seal(native)
    gold = study.read(native / "metadata.json")
    reviewed = {(r["id"], r["tier"], r["arm"]): r for r in study.read(native / "reviews.json")["rows"]}
    captures = study.read(native / "answers.json")
    by_group = defaultdict(lambda: defaultdict(list))
    by_pair = defaultdict(dict)
    actions = defaultdict(Counter)
    physical = {}
    for a in captures:
        q, t, arm = a["id"], a["tier"], a["arm"]
        g = gold[q]
        vote = reviewed[q, t, arm]
        tr = a["trace"] or {}
        valid = tr.get("valid")
        if tr:
            actions[arm][tr["action"]] += 1
            if tr.get("id"):
                actions[arm]["selectedCorrectSource"] += tr["id"] in g["targetIds"]
            if not valid:
                actions[arm]["invalid"] += 1
        used = a["usage"]
        row = dict(
            id=q,
            tier=t,
            arm=arm,
            panel=g["panel"],
            family=g["family"],
            subject=tuple(sorted(g["subjectIds"])),
            supported=bool(vote["supported"] and not a["failed"]),
            correct=bool(vote["correct"] and not a["failed"]),
            failed=a["failed"],
            calls=len(a["calls"]),
            gross=used.get("input_tokens", 0) + used.get("output_tokens", 0),
            input=used.get("input_tokens", 0),
            cached=used.get("cached_input_tokens", 0),
            output=used.get("output_tokens", 0),
            finalSource=a["sourceTokens"],
            cumulativeSource=a["cumulativeSourceTokens"],
            menu=a["menuTokens"],
            seconds=a["elapsedMs"] / 1000 if a["elapsedMs"] is not None else None,
            operationMS=a["operationMS"],
        )
        for call in a["calls"]:
            key = call["receipt"]
            if key in physical:
                assert physical[key] == call
            physical[key] = call
        for group in ("all", t, g["panel"], g["family"], g["panel"] + "/" + g["family"]):
            by_group[group][arm].append(row)
        by_pair[q, t][arm] = row
    stats = {}
    for g, arms in by_group.items():
        stats[g] = {}
        for arm, rows in arms.items():
            times = [r["seconds"] for r in rows if r["seconds"] is not None]
            stats[g][arm] = dict(
                n=len(rows),
                **{k: sum(r[k] for r in rows) for k in ("supported", "correct", "failed")},
                **{
                    k: mean(r[k] for r in rows)
                    for k in (
                        "calls",
                        "gross",
                        "input",
                        "cached",
                        "output",
                        "finalSource",
                        "cumulativeSource",
                        "menu",
                        "operationMS",
                    )
                },
                medianAnswerSeconds=median(times) if times else None,
                p95AnswerSeconds=float(np.quantile(times, 0.95)) if times else None,
            )

    def gain(key):
        cols = stats[key]
        return (
            100
            * (cols["sourceTools"]["supported"] - max(cols[a]["supported"] for a in STATIC))
            / cols["sourceTools"]["n"]
        )

    pairs = [(q, t, rs) for (q, t), rs in by_pair.items()]
    ci = interval(pairs)
    checks = dict(
        fivePoints=gain("all") >= 5,
        positiveBothModels=all(gain(t) > 0 for t in study.native.MODELS),
        positiveBothPanels=all(gain(p) > 0 for p in "AB"),
        positiveLowerBound=ci["sourceVsBestOrdinary"][0] > 0,
    )
    assert len(packets) == 48 and len(by_pair) == 96 and len(captures) == 96 * 7
    study.write_once(
        native / "results.json",
        dict(
            groups=stats,
            paired95PP=ci,
            sourceClusterSensitivityPP=interval(pairs, True),
            adoptionChecks=checks,
            passesAccuracyGate=all(checks.values()),
            differenceVsBestOrdinaryPP=gain("all"),
            actions={k: dict(v) for k, v in actions.items()},
            distinctPhysicalCalls=len(physical),
            actualPhysicalTokens=sum(
                c["charged"].get("input_tokens", 0) + c["charged"].get("output_tokens", 0) for c in physical.values()
            ),
            source=study.filehash(native / "answers.json"),
            reviews=study.filehash(native / "reviews.json"),
        ),
    )
    print({a: v["supported"] for a, v in stats["all"].items()}, flush=True)


if __name__ == "__main__":
    run()
