"""Summarize paired government article outcomes and audit literal source annotations."""

from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study


def counts(rows, ids, arm, other, field):
    cand = [int(rows[i, arm][field]) for i in ids]
    base = [int(rows[i, other][field]) for i in ids]
    diffs = np.array(cand) - base
    replicas = np.random.default_rng(61726).choice(diffs, size=(10000, len(ids)), replace=True).mean(axis=1) * 100
    return dict(
        n=len(ids),
        candidate=sum(cand),
        comparator=sum(base),
        gains=int((diffs > 0).sum()),
        losses=int((diffs < 0).sum()),
        deltaPP=float(100 * diffs.mean()),
        ci95pp=np.quantile(replicas, [0.025, 0.975]).tolist(),
        meanTokens=[mean(rows[i, a]["tokens"] for i in ids) for a in (arm, other)],
    )


def main():
    out = trial.OUT
    checks = {}
    files = {}
    data = defaultdict(dict)
    audited = {r["id"]: r for r in study.read(out / "literal-reference-audit.json")["rows"]}
    required = {}
    for panel in ("A", "B"):
        scope = out / panel
        gold = study.read(scope / "gold.json")
        proofs = {r["id"]: r for r in study.read(scope / "proof.json")}
        inputs = study.read(scope / "files.json")
        categories = {r["id"]: r["genre"] for r in gold}
        original = {k: (scope / "corpus" / k).read_text() for k in inputs}
        for r in gold:
            key = r["id"]
            assert key not in files and r["sourceDocument"] not in files.values()
            files[key] = r["sourceDocument"]
            p = proofs[key]
            pieces = [original[p["document"]][lo:hi] for lo, hi, _, _ in p["solution"]]
            assert [s["quote"] for s in r["facts"][0]["evidence"]] == pieces
            required[key] = {
                "panel": panel,
                "genre": categories[key],
                "firstWitnessFraction": min(z[0] for z in p["solution"]) / len(original[p["document"]]),
                "usable": audited[key]["classification"] == "usable",
            }
        for row in study.read(scope / "source-results.json")["rows"]:
            key = (row["scope"], row["cap"])
            data[key][row["id"], row["arm"]] = row
        checks[panel] = study.filehash(scope / "source-results.json")
    groups = {
        "all": list(files),
        "usable": [i for i, r in required.items() if r["usable"]],
        "ssa": [i for i, r in required.items() if r["genre"] == "ssa"],
        "va": [i for i, r in required.items() if r["genre"] == "va"],
    }
    summary = []
    for (scope, cap), rows in sorted(data.items()):
        for cohort, ids in groups.items():
            for other in trial.ARMS[:-1]:
                for field in ("solution", "solutionAndCondition"):
                    metrics = counts(rows, ids, "wholeSection", other, field)
                    summary.append(dict(scope=scope, cap=cap, group=cohort, baseline=other, outcome=field, **metrics))
    study.write_once(
        out / "paired-summary.json",
        dict(
            sourceFiles=checks,
            manualAuditSHA256=study.filehash(out / "literal-reference-audit.json"),
            method="10,000 paired article-level percentile bootstrap draws. Exactly one question per article. "
            "Intervals are descriptive and unadjusted for many routes and budgets.",
            officialSpanPosition=required,
            comparisons=summary,
        ),
    )


if __name__ == "__main__":
    main()
