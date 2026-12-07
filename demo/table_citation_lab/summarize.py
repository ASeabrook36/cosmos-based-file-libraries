"""Join paired answer grades, verified source delivery, calls, provider usage, and source opening costs."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict

import audit
import trial


def data(rows, key):
    return [r[key] for r in rows]


def makesummary(rows):
    sums = {
        k: sum(data(rows, k))
        for k in (
            "correct",
            "supported",
            "openingComplete",
            "finalComplete",
            "usedCombinedCitation",
            "userPromptTokens",
            "turns",
            "inputTokens",
            "cachedInputTokens",
            "outputTokens",
            "providerTokens",
            "viewTokens",
            "unresolved",
        )
    }
    return dict(
        n=len(rows),
        **sums,
        medianSeconds=round(statistics.median(data(rows, "elapsedMs")) / 1000, 3),
        followupQuestions=sum(r["turns"] > 1 for r in rows),
    )


def paired(rows, control, treatment, field):
    index = {(r["id"], r["arm"]): r for r in rows}
    diffs = defaultdict(list)
    for r in rows:
        if r["arm"] == control:
            other = index[r["id"], treatment]
            a, b = r[field], other[field]
            diffs["wins" if b > a else "losses" if b < a else "ties"].append(r["id"])
    return {k: sorted(diffs[k]) for k in ("wins", "losses", "ties")}


def summary():
    grade_rows = {}
    reports = {}
    for arm, base in (("primary", trial.OUT), ("recovery", trial.OUT / "recovery")):
        review = trial.read(base / "reviews.json")
        grade_rows.update({(r["tier"], r["id"], r["arm"]): r for r in review["rows"]})
        reports[arm] = {
            "distinctAnswers": review["distinctCases"],
            "adjudications": len({r["caseId"] for r in review["rows"] if r["adjudicated"]}),
        }
    coverage = trial.read(trial.OUT / "evidence-audit.json")
    facts = {q["id"]: q for f in (trial.HERE / "fixture").glob("*/gold.json") for q in trial.read(f)}
    results = []
    for tier in trial.MODELS:
        for base in (trial.OUT, trial.OUT / "recovery"):
            for r in audit.traces(tier, base):
                key = r["id"]
                grade = grade_rows[tier, key, r["arm"]]
                sources = [s for p in r["searches"] for s in p["sources"]]
                first = audit.covers(facts[key], r["searches"][0]["sources"])
                all_facts = audit.covers(facts[key], sources)
                usage = r["usage"]
                record = dict(
                    tier=tier,
                    id=key,
                    arm=r["arm"],
                    family=r["family"],
                    correct=grade["correct"],
                    supported=grade["supported"],
                    adjudicated=grade["adjudicated"],
                    turns=len(r["turns"]),
                    openingComplete=all(first),
                    finalComplete=all(all_facts),
                    elapsedMs=r["elapsedMs"],
                    userPromptTokens=sum(t["promptTokens"] for t in r["turns"]),
                    viewTokens=sum(p["viewTokens"] for p in r["searches"]),
                    inputTokens=usage["input_tokens"],
                    cachedInputTokens=usage.get("cached_input_tokens", 0),
                    outputTokens=usage["output_tokens"],
                    providerTokens=usage["input_tokens"] + usage["output_tokens"],
                    usedCombinedCitation=bool(r["binding"]["locations"]),
                    unresolved=len(grade["unresolved"]),
                    failure=r["failure"],
                )
                results.append(record)
    out = {
        "freshByModel": {},
        "grades": reports,
        "openingViewTokens": coverage["initialTokens"],
        "verifiedBindings": coverage["uniqueAuditedBindings"],
        "perAnswer": results,
        "ordinaryLineOpening": {},
    }
    for tier in trial.MODELS:
        rows = [r for r in results if r["tier"] == tier]
        arms = sorted({r["arm"] for r in rows})
        out["freshByModel"][tier] = {}
        for group in ("all", "openingIncomplete", "noaa", "palmer"):
            matched = [
                r
                for r in rows
                if group == "all" or r["family"] == group or (group == "openingIncomplete" and not r["openingComplete"])
            ]
            out["freshByModel"][tier][group] = {a: makesummary([r for r in matched if r["arm"] == a]) for a in arms}
        out["freshByModel"][tier]["paired"] = {
            f"{a}_to_{b}": {k: paired(rows, a, b, k) for k in ("correct", "supported", "finalComplete")}
            for a, b in (("current", "long"), ("current", "compact"), ("long", "compact"), ("compact", "lookup"))
        }
    for series in ("prior", "fresh"):
        base = trial.OUT / "line-open" / series
        rows = trial.read(base / "reviews.json")["rows"]
        diagnostics = trial.read(base / "openings.json")
        out["ordinaryLineOpening"][series] = {}
        for tier in trial.MODELS:
            scores = [r for r in rows if r["tier"] == tier]
            check = [r for r in diagnostics if r["tier"] == tier]
            out["ordinaryLineOpening"][series][tier] = {
                a: dict(Counter({k: sum(r[k] for r in scores if r["arm"] == a) for k in ("correct", "supported")}))
                for a in ("literal", "with_headers")
            }
            out["ordinaryLineOpening"][series][tier].update(
                n=len(check),
                questionsWithOpenings=sum(bool(r["openings"]) for r in check),
                medianLocalMs=round(statistics.median(r["localMs"] for r in check), 3),
                paired=paired(scores, "literal", "with_headers", "supported"),
            )
    trial.save(trial.OUT / "summary.json", out)
    for tier in trial.MODELS:
        print(
            tier,
            {
                a: (r["correct"], r["supported"], r["turns"], r["providerTokens"], r["medianSeconds"])
                for a, r in out["freshByModel"][tier]["all"].items()
            },
        )
        for series in ("prior", "fresh"):
            print(series, tier, out["ordinaryLineOpening"][series][tier])


if __name__ == "__main__":
    summary()
