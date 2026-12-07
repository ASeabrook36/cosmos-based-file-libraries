"""Join original tech-note source exposure, title-aware ranking, role controls and independently audited questions."""

from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.eval import (
    doc2dial_neighbors,
    study,
    techqa_field_pairs,
    techqa_source,
    techqa_title_search,
)


def difference(rows):
    rng = np.random.default_rng(6172026)
    groups = defaultdict(list)
    for panel, change in rows:
        groups[panel].append(change)
    draws = sum(np.asarray(v)[rng.integers(len(v), size=(10000, len(v)))].sum(axis=1) for v in groups.values()) / len(
        rows
    )
    return dict(
        n=len(rows),
        gainPP=100 * mean(v for _, v in rows),
        pairedSource95PP=(100 * np.quantile(draws, [0.025, 0.975])).tolist(),
        wins=sum(v == 1 for _, v in rows),
        losses=sum(v == -1 for _, v in rows),
    )


def run():
    src = techqa_source.OUT
    pair = techqa_field_pairs.OUT
    title = techqa_title_search.OUT
    baseline = study.read(src / "source-results.json")
    field = study.read(pair / "results.json")
    t = study.read(title / "outcomes.json")
    audit = study.read(src / "independent-source-audit.json")
    gold = {r["id"]: r["classification"] for r in audit["rows"]}
    assert len(gold) == 8
    entry = {(r["cohort"], r["panel"], r["id"], r["arm"], r["title"]): r for r in t["rows"]}
    delta = {}
    resources = []
    index = []
    for family in ("original", "new", "techqa"):
        for panel in "AB":
            physical = study.read(title / f"{family}-{panel}.json")
            for rec in physical["indexes"]:
                index.append(dict(family=family, panel=panel, **rec))
            for r in physical["rows"]:
                resources.append(
                    dict(
                        family=family,
                        panel=panel,
                        arm=r["arm"],
                        title=r["title"],
                        id=r["id"],
                        ms=r["queryMs"],
                        tokens=r["tokens"],
                    )
                )
    for family in ("original", "new", "techqa", "all"):
        methods = {}
        for arm in doc2dial_neighbors.ARMS:
            with_title = [
                (p, int(r["complete"]) - int(entry[f, p, i, a, False]["complete"]))
                for (f, p, i, a, shown), r in entry.items()
                if (family == "all" or f == family) and a == arm and shown
            ]
            methods[arm] = difference(with_title)
        delta[family] = methods
    local = []
    for a in doc2dial_neighbors.ARMS:
        for prefix in (True, False):
            rr = [r for r in resources if r["family"] == "techqa" and r["arm"] == a and r["title"] == prefix]
            ix = {"near125": "fixed125", "near190": "fixed190"}.get(a, a)
            sizes = [r for r in index if r["family"] == "techqa" and r["arm"] == ix and r["title"] == prefix]
            local.append(
                dict(
                    arm=a,
                    title=prefix,
                    n=len(rr),
                    p50p95Ms=np.quantile([s["ms"] for s in rr], [0.5, 0.95]).tolist(),
                    meanSourceTokens=mean(s["tokens"] for s in rr),
                    ownUnits=sum(v["units"] for v in sizes),
                    ownVectorBytes=sum(v["vectorBytes"] for v in sizes),
                    ownLexicalBytes=sum(v["lexicalBytes"] for v in sizes),
                )
            )
    checked = {}
    for label in ("usable", "partial", "all-checked"):
        ids = {i for i, c in gold.items() if label == "all-checked" or c == label}
        base = [z for z in baseline["rows"] if z["scope"] == "library" and z["cap"] == 300 and z["id"] in ids]
        ctl = [r for r in t["rows"] if r["cohort"] == "techqa" and r["title"] and r["id"] in ids]
        rel = [r for r in field["rows"] if r["id"] in ids]
        checked[label] = dict(
            n=len(ids),
            ids=sorted(ids),
            frozenSections={a: sum(r["complete"] for r in base if r["arm"] == a) for a in doc2dial_neighbors.ARMS},
            sameTitleOnAll={a: sum(r["complete"] for r in ctl if r["arm"] == a) for a in doc2dial_neighbors.ARMS},
            pairedFields={a: sum(r["outcomes"][a]["complete"] for r in rel) for a in techqa_field_pairs.ARMS},
        )
    wording = []
    for cohort in ("A", "B", "all"):
        for group in (
            "active-under-five",
            "active-five-through-nine",
            "active-ten-or-more",
            "all-except-active-ten-or-more",
        ):
            subset = []
            for r in field["rows"]:
                if cohort != "all" and r["panel"] != cohort:
                    continue
                run = max((s["longestSharedConsecutiveWords"] for s in r["sourceTriggerOverlap"]), default=0)
                select = {
                    "active-under-five": r["activated"] and run < 5,
                    "active-five-through-nine": r["activated"] and 5 <= run < 10,
                    "active-ten-or-more": r["activated"] and run >= 10,
                    "all-except-active-ten-or-more": not r["activated"] or run < 10,
                }
                if select[group]:
                    subset.append(r)
            if not subset:
                continue
            wording.append(
                dict(
                    cohort=cohort,
                    group=group,
                    n=len(subset),
                    active=sum(r["activated"] for r in subset),
                    count={a: sum(r["outcomes"][a]["complete"] for r in subset) for a in techqa_field_pairs.ARMS},
                    medianShareOfQuery=np.median(
                        [
                            max((s["sharedRunFractionOfQuestion"] for s in r["sourceTriggerOverlap"]), default=0.0)
                            for r in subset
                        ]
                    ),
                    medianQueryWordSetCoverage=np.median(
                        [
                            max((s["questionWordSetCoverage"] for s in r["sourceTriggerOverlap"]), default=0.0)
                            for r in subset
                        ]
                    ),
                )
            )
    study.write_once(
        src / "combined-source-summary.json",
        dict(
            method="All primary retrieval methods replay their exact original source opening. The paired-field "
            "baselines retain the title-inclusive 125-token raw and neighboring views exactly. Local timing uses "
            "one fresh embedding and lookup per query/arm, on a shared machine. Title/no-title blocks ran "
            "sequentially. Paired bootstrap draws keep the original release cohort fixed. Source only.",
            inputs={
                str(p.relative_to(study.ROOT)): study.filehash(p)
                for p in [
                    src / "source-results.json",
                    title / "outcomes.json",
                    pair / "results.json",
                    src / "independent-source-audit.json",
                ]
            },
            titleWithinArm=delta,
            techqaTimedRetrieval=local,
            independentReviewSubsets=checked,
            userAndSourceQuestionWording=wording,
        ),
    )
    print("Combined source summary ready", flush=True)


if __name__ == "__main__":
    run()
