"""Connect native answer changes to specific original questions and shown source witnesses."""

from collections import Counter, defaultdict

from demo.library_transfer.eval import doc2dial_neighbor_total as comparison
from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import study


def run():
    source = study.read(comparison.DEST / "source-geometry.json")["rows"]
    exposure = {(r["id"], r["arm"]): r["complete"] for r in source if r["scope"] == "library"}
    detail = []
    summaries = []
    nominated = []
    for label, stage in trial.STAGES.items():
        design, packets = study.verify_seal(stage)
        gold = {q["id"]: q for q in study.read(stage / "fixture/gold.json")}
        ans = {(r["id"], r["tier"], r["arm"]): r for r in study.read(stage / "answers.json")}
        reviews = study.read(stage / "reviews.json")
        assert reviews["answersSHA256"] == study.filehash(stage / "answers.json")
        judgments = {(r["id"], r["tier"], r["arm"]): r for r in reviews["rows"]}
        src = trial.SOURCES[label]
        _, audits = comparison.independent(label, src)
        first = {r["id"]: r["classification"] for r in study.read(src / "literal-reference-audit.json")["rows"]}
        panels = study.read(stage / "panels.json")
        for arm in design["arms"][:-1]:
            group = []
            for qid, q in gold.items():
                support = {}
                ids = []
                for tier in study.native.MODELS:
                    vs = [judgments[qid, tier, a] for a in (arm, "wholeSection")]
                    support[tier] = tuple(int(v["supported"]) for v in vs)
                    ids.append(dict(tier=tier, baselineCase=vs[0]["caseId"], sectionCase=vs[1]["caseId"]))
                delta = [c - b for b, c in support.values()]
                shows = [exposure[qid, a] for a in (arm, "wholeSection")]
                rec = dict(
                    cohort=label,
                    panel=panels[qid],
                    id=qid,
                    agency=q["genre"],
                    question=q["question"],
                    document=q["sourceDocument"],
                    firstSourceAudit=first[qid],
                    independentSourceAudit=audits[qid][1],
                    independentWording=audits[qid][0],
                    baseline=arm,
                    baselineExposedOriginalMark=shows[0],
                    sectionExposedOriginalMark=shows[1],
                    supportedBaselineThenSections={k: list(v) for k, v in support.items()},
                    caseIds=ids,
                )
                detail.append(rec)
                group.append((rec, delta))
            changes = Counter()
            both = defaultdict(list)
            for r, scores in group:
                flags = (int(r["baselineExposedOriginalMark"]), int(r["sectionExposedOriginalMark"]))
                for dx in scores:
                    changes[flags, dx] += 1
                if scores[0] == scores[1] and scores[0]:
                    both[scores[0]].append(r)
            summaries.append(
                dict(
                    cohort=label,
                    baseline=arm,
                    modelPairsByOriginalMark=[
                        dict(baselineExposed=bool(a), sectionsExposed=bool(b), sectionWin=t, n=num)
                        for ((a, b), t), num in sorted(changes.items())
                    ],
                    bothTiersImproved=[r["id"] for r in both[1]],
                    bothTiersWorsened=[r["id"] for r in both[-1]],
                )
            )
            if arm == "fixed125":
                for direction, candidates in both.items():
                    if not candidates:
                        continue
                    # A success and a failure in each cohort, by reproducible order blind to answer text.
                    key = min(
                        candidates,
                        key=lambda r: (
                            r["firstSourceAudit"] != "usable",
                            r["independentSourceAudit"] not in ("usable", "sufficient"),
                            r["independentWording"] != "anchored",
                            study.qc.digest(("government-native-example-v1/" + r["id"]).encode()),
                        ),
                    )
                    i = key["id"]
                    a = {}
                    for name in (arm, "wholeSection"):
                        a[name] = dict(
                            returnedText=packets[i][name]["text"],
                            answers={
                                t: dict(answer=ans[i, t, name]["answer"], judgeReason=judgments[i, t, name]["reason"])
                                for t in study.native.MODELS
                            },
                        )
                    nominated.append(dict(**key, direction=direction, originalReply=gold[i]["answer"], readers=a))
    study.write_once(
        comparison.DEST / "paired-examples.json",
        dict(
            method="All per-question deltas for the two independent answer models, versus each conventional "
            "and artificial-section comparator. For each cohort show one paired double-win and one double-loss "
            "versus fixed125 when present, preferring usable, independently usable, anchored original references, "
            "then sorting a deterministic salted hash. These cases illustrate a measured change; the aggregate "
            "estimates use all questions.",
            examples=nominated,
            summaries=summaries,
            rows=detail,
        ),
    )
    print([(r["cohort"], r["direction"], r["id"], r["question"]) for r in nominated], flush=True)


if __name__ == "__main__":
    run()
