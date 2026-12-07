"""Seal type- and size-conditioned reading choices, then score the exact observed model calls."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study

from .reader import CAP, HERE, OUT, STATIC, load, questions, sources, tokens

DEST = OUT / "deployment"
STAGE = study.root_for("mixed-operations-native")
POLICY = "firstHit"
MENU = "hideUnusedSchema"
ARMS = (*STATIC, "readingTools", "sourceTools", POLICY, MENU)


def decide(offers, doc, whole_tokens):
    actions = offers[0]["specialized"]["actions"]
    if "list_editions" in actions:
        arm = "sourceTools"
    elif "calculate" in actions:
        arm = "whole425" if whole_tokens <= CAP else "sourceTools"
    else:
        arm = "near425"
    specialist_available = any({"calculate", "list_editions"}.intersection(o["specialized"]["actions"]) for o in offers)
    return dict(
        firstHit=arm,
        hideUnusedSchema="sourceTools" if specialist_available else "readingTools",
        sourceId=doc["id"],
        revision=doc["revision"],
        firstActions=actions,
        completeSourceTokens=whole_tokens,
    )


def freeze():
    path = DEST / "choices.json"
    if not path.exists() and (STAGE / "reviews.json").exists():
        raise ValueError("The prospective policy must be locked before mixed-library grading")
    inputs = [HERE / "policy-protocol.md", Path(__file__), STAGE / "freeze.json"]
    choices = {}
    for panel in "AB":
        base = OUT / panel / "hybrid"
        inputs.append(base / "complete.json")
        verified = study.read(base / "complete.json")["receipts"]
        docs = {d["id"]: d for d in sources(panel)}
        size = {k: tokens("[S1] " + d["title"] + "\n" + d["text"]) for k, d in docs.items()}
        for q in questions(panel):
            uid = q["id"]
            payload = base / (uid + ".json.gz")
            assert uid not in choices and study.filehash(payload) == verified[uid]
            offers = load(payload)["offers"]
            d = docs[offers[0]["id"]]
            choices[uid] = dict(panel=panel, **decide(offers, d, size[d["id"]]))
    assert len(choices) == 48
    DEST.mkdir(parents=True, exist_ok=True)
    study.write_once(
        path,
        dict(
            inputs={str(p.relative_to(study.ROOT)): study.filehash(p) for p in inputs},
            choices=choices,
            counts={a: dict(Counter(x[a] for x in choices.values())) for a in (POLICY, MENU)},
        ),
    )
    return choices


def summarize(rows):
    return dict(
        n=len(rows),
        **{k: sum(r[k] for r in rows) for k in ("supported", "correct", "failed")},
        **{
            k: mean(r[k] for r in rows)
            for k in (
                "gross",
                "input",
                "cached",
                "output",
                "calls",
                "evidence",
                "cumulativeEvidence",
                "menu",
                "operationMS",
            )
        },
        medianSeconds=median(v for r in rows if (v := r["seconds"]) is not None),
        denominatorSeconds=sum(r["seconds"] is not None for r in rows),
    )


def paired(pairs):
    rng = np.random.default_rng(834901)
    groups = defaultdict(list)
    subjects = defaultdict(dict)
    for (uid, _tier), rows in pairs.items():
        sample = rows[POLICY]
        subjects[sample["panel"], sample["family"]].setdefault(uid, []).append([rows[a]["supported"] for a in ARMS])
    for key, qs in subjects.items():
        for tiers in qs.values():
            assert len(tiers) == 2
            groups[key].append(np.sum(tiers, axis=0))
    totals = np.zeros((10000, len(ARMS)))
    for items in groups.values():
        v = np.asarray(items)
        totals += v[rng.integers(len(v), size=(len(totals), len(v)))].sum(axis=1)
    strongest = totals[:, : len(STATIC)].max(axis=1)
    return {
        a: np.quantile(100 * (totals[:, ARMS.index(a)] - strongest) / len(pairs), [0.025, 0.975]).tolist()
        for a in (POLICY, MENU)
    }


def score():
    chosen = freeze()
    primary = study.read(STAGE / "results.json")
    assert study.filehash(STAGE / "answers.json") == primary["source"]
    assert study.filehash(STAGE / "reviews.json") == primary["reviews"]
    grades = {(r["id"], r["tier"], r["arm"]): r for r in study.read(STAGE / "reviews.json")["rows"]}
    gold = study.read(STAGE / "metadata.json")
    pairs = defaultdict(dict)
    for x in study.read(STAGE / "answers.json"):
        uid, t, a = x["id"], x["tier"], x["arm"]
        g = grades[uid, t, a]
        use = x["usage"]
        pairs[uid, t][a] = dict(
            supported=int(bool(g["supported"] and not x["failed"])),
            correct=int(bool(g["correct"] and not x["failed"])),
            failed=int(x["failed"]),
            calls=len(x["calls"]),
            input=use.get("input_tokens", 0),
            output=use.get("output_tokens", 0),
            cached=use.get("cached_input_tokens", 0),
            gross=use.get("input_tokens", 0) + use.get("output_tokens", 0),
            evidence=x["sourceTokens"],
            cumulativeEvidence=x["cumulativeSourceTokens"],
            menu=x["menuTokens"],
            operationMS=x["operationMS"],
            seconds=x["elapsedMs"] / 1000 if x["elapsedMs"] is not None else None,
            panel=gold[uid]["panel"],
            family=gold[uid]["family"],
        )
    groups = defaultdict(lambda: defaultdict(list))
    for (uid, tier), row in pairs.items():
        assert set(row) == set(ARMS[:-2])
        for a in (POLICY, MENU):
            row[a] = row[chosen[uid][a]]
        for a, r in row.items():
            for key in ("all", tier, r["panel"], r["family"]):
                groups[key][a].append(r)
    assert len(pairs) == 96
    stats = {k: {a: summarize(rows) for a, rows in arms.items()} for k, arms in groups.items()}
    overall = stats["all"]
    best = min(STATIC, key=lambda a: (-overall[a]["supported"], overall[a]["gross"], overall[a]["medianSeconds"]))
    intervals = paired(pairs)

    def diff(k):
        g = stats[k]
        return 100 * (g[POLICY]["supported"] - max(g[a]["supported"] for a in STATIC)) / g[POLICY]["n"]

    for a in STATIC:
        assert overall[a]["supported"] == primary["groups"]["all"][a]["supported"]
    checks = dict(
        fivePoints=diff("all") >= 5,
        gainBothModels=all(diff(t) > 0 for t in study.native.MODELS),
        gainBothLibraries=all(diff(p) > 0 for p in "AB"),
        lower95Positive=intervals[POLICY][0] > 0,
        noMoreGrossTokens=overall[POLICY]["gross"] <= overall[best]["gross"],
        noSlowerMedian=overall[POLICY]["medianSeconds"] <= overall[best]["medianSeconds"],
    )
    study.write_once(
        DEST / "results.json",
        dict(
            choices=study.filehash(DEST / "choices.json"),
            groups=stats,
            paired95PP=intervals,
            strongestOrdinary=best,
            checks=checks,
            passesAll=all(checks.values()),
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("freeze", "score"))
    if cli.parse_args().stage == "freeze":
        freeze()
    else:
        score()
