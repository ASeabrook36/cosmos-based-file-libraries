"""Evaluate the locked source-size/wording policy using complete paired native receipts."""
from collections import defaultdict
from statistics import mean, median
from time import sleep

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from . import prepare, report, routing


def paired(values):
    strata = defaultdict(list)
    for (panel, cohort, uid), responses in values.items():
        strata[panel, cohort].append(sum(responses))
    n = sum(map(len, values.values()))
    rng = np.random.default_rng(81764)
    resamples = np.zeros(5000)
    for scores in strata.values():
        v = np.asarray(scores)
        resamples += v[rng.integers(len(v), size=(len(resamples), len(v)))].sum(axis=1)
    return dict(n=n, changePP=round(100 * sum(map(sum, values.values())) / n, 2),
                intervalPP=[round(float(v), 2) for v in np.quantile(100 * resamples / n, [.025, .975])],
                wins=sum(v > 0 for s in values.values() for v in s), losses=sum(v < 0 for s in values.values() for v in s))


def compile_scores():
    root = routing.OUT
    lock = study.read(root / "lock.json")
    assert study.filehash(root / "routes.json") == lock["routes"]
    inputs = study.read(root / "routes.json")
    decisions = {(r["id"], r["cap"]): r for r in inputs if r["holdout"]}
    groups = defaultdict(dict)
    for row in report.load():
        if (row["id"], row["cap"]) in decisions:
            groups[row["id"], row["cap"], row["tier"]][row["arm"]] = row
    assert len(groups) == 28 * 2 * 2
    paths = defaultdict(list)
    differences = defaultdict(lambda: defaultdict(list))
    for (uid, cap, tier), arms in groups.items():
        route = decisions[uid, cap]
        chosen = arms[route["choice"]]
        choices = dict(selective=chosen, ordinary=arms["ordinary"], full=arms["full"],
                       sameTriggerVisible=arms["visible"] if route["choice"] == "full" else arms["ordinary"])
        for label, r in choices.items():
            for group in ("both", tier):
                paths[cap, group, label].append(r)
                for metric in ("exact", "supported"):
                    if chosen[metric] is not None:
                        differences[cap, group, label, metric][r["panel"], r["cohort"], uid].append(
                            int(chosen[metric]) - int(r[metric]))
    results = {}
    for (cap, group, label), rows in paths.items():
        item = report.metrics(rows)
        item["medianSeconds"] = round(median(q["seconds"] for q in rows), 2)
        item["uncachedInput"] = round(mean(q["input_tokens"] - q["cached_input_tokens"] for q in rows), 2)
        for metric in ("exact", "supported"):
            d = differences.get((cap, group, label, metric))
            if d:
                item[metric + "PairedAgainstSelective"] = paired(d)
        results[f"{cap}/{group}/{label}"] = item
    data = dict(n=28, results=results, routes=lock["routes"],
                completeSupport=(prepare.OUT / "final-grades.json").exists(),
                totalTrigger={str(cap): sum(r["cap"] == cap and r["choice"] == "full" for r in decisions.values())
                              for cap in (160, 900)})
    return data


def emit():
    data = compile_scores()
    outfile = routing.OUT / ("supported" if data["completeSupport"] else "denotations")
    study.write_once(outfile.with_suffix(".json"), data)
    lines = ["# Choose when to spend a second model turn on a table",
             "The fixed rule asks for a table operation only when the question uses an existing quantity or comparison phrase and the complete original table with a source citation exceeds the budget. All other requests use the ordinary one-turn reader. The counts below cover the 28 reserved tables outside the four-question interim analysis. The parent experiment selected half its questions for quantity wording. The policy uses existing final answers and charges both model calls whenever it selects the tool path."]
    results = data["results"]
    for cap in (160, 900):
        lines.append(f"## {cap} source tokens")
        lines.append(f"The policy used the extra turn on {data['totalTrigger'][str(cap)]} of the 28 questions.")
        lines.append(table(["Tier", "Path", "Exact", "Supported", "Host input / cached / output",
                            "Mean source", "Median seconds", "Mean model calls"], [
            [tier, label, f"{r['exact']}/{r['n']}", r["supported"] if r["supported"] is not None else "pending",
             f"{r['input_tokens']} / {r['cached_input_tokens']} / {r['output_tokens']}", r["sourceTokens"],
             r["medianSeconds"], r["modelSessions"]]
            for tier in ("both", *study.native.MODELS) for label in ("selective", "ordinary", "full", "sameTriggerVisible")
            for r in [results[f"{cap}/{tier}/{label}"]]]))
        lines.append(table(["Selective vs", "Outcome", "Wins", "Losses", "Difference pp", "95% source interval"], [
            [label, metric, d["wins"], d["losses"], d["changePP"], d["intervalPP"]]
            for label in ("ordinary", "full", "sameTriggerVisible") for metric in ("exact", "supported")
            for d in [results[f"{cap}/both/{label}"].get(metric + "PairedAgainstSelective")] if d]))
    outfile.with_suffix(".md").write_text("\n\n".join(lines) + "\n")


if __name__ == "__main__":
    for filename in ("answers.json", "final-grades.json"):
        while not (prepare.OUT / filename).exists():
            sleep(30)
        emit()
