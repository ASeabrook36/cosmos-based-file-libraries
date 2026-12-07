"""Replay the two initial blinded grade decisions for the menu comparison."""

import argparse
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import bank, select


def supported(vote):
    return (
        all(f["correct"] and f["supported"] for f in vote["facts"])
        and not vote["extraWrong"]
        and not vote["extraUnsupported"]
    )


def judgments(stage, arms):
    grades = study.read(stage / "reviews.json")
    assert grades["answersSHA256"] == study.filehash(stage / "answers.json")
    votes = defaultdict(dict)
    for group in grades["reviews"]:
        rec = study.read(stage / "sessions" / group["receipt"] / "receipt.json")
        assert rec["thread"] == group["thread"]
        assert rec["decision"]["cases"] == group["decisions"]
        for entry in group["decisions"]:
            key = entry["caseId"]
            assert group["role"] not in votes[key]
            votes[key][group["role"]] = supported(entry)
    rows = []
    for r in grades["rows"]:
        if r["arm"] not in arms:
            continue
        v = votes[r["caseId"]]
        assert v.keys() in ({0, 1}, {0, 1, 2}) and not r["reusedGrade"]
        assert v[max(v)] == r["supported"]
        assert v[0] == v[1] or 2 in v
        rows.append(
            dict(
                id=r["id"],
                tier=r["tier"],
                arm=r["arm"],
                final=r["supported"],
                first=v[0],
                second=v[1],
                disagreement=v[0] != v[1],
                adjudicated=2 in v,
            )
        )
    return rows


def summarize(rows):
    totals = {}
    for tier in ("both", *study.native.MODELS):
        chosen = [r for r in rows if tier in ("both", r["tier"])]
        totals[tier] = {}
        for arm in sorted({r["arm"] for r in chosen}):
            data = [r for r in chosen if r["arm"] == arm]
            totals[tier][arm] = {
                "n": len(data),
                **{
                    field: sum(r[field] for r in data)
                    for field in ("first", "second", "final", "disagreement", "adjudicated")
                },
            }
    return totals


def plan():
    study.write_once(
        bank.MAIN / "grade-sensitivity-plan.json",
        dict(
            implementation=study.filehash(Path(__file__)),
            newStudies=[study.filehash(p / "freeze.json") for p in (bank.MAIN, bank.ORDINARY)],
            comparison="Replay the first and second blind verdict separately. Keep the frozen "
            "adjudicated primary analysis, all rows and the original human-question stratum. "
            "All menu readers remain blinded to both verdicts. The two grades use distinct rubric "
            "roles and separate sessions. They share one model and therefore need not be independent.",
        ),
    )


def main():
    plan()
    original = study.root_for("capability-menu-independent")
    old = judgments(original, ("static", "verified"))
    arr = judgments(bank.MAIN, ("static", "verified")) + judgments(bank.ORDINARY, ("flat", "nearby"))
    human = {r["id"] for r in study.read(select.OUT / "original-reference.json") if r["family"] != "contract"}
    assert len(old) == 24 * 2 * 2 and len(arr) == 40 * 2 * 4
    groups = {
        "Original 24 files": old,
        "Replication 32 human questions": [r for r in arr if r["id"] in human],
        "Replication all 40 files": arr,
    }
    output = {g: summarize(rs) for g, rs in groups.items()}
    study.write_once(bank.MAIN / "grade-sensitivity.json", dict(metrics=output, rows=arr, original=old))
    body = [
        "# Sensitivity to each initial blinded reviewer",
        "The same source packets and native answers were independently graded in two sessions using "
        "different rubric roles on the same underlying model. The primary counts use the frozen "
        "adjudication rule. Initial reviewer counts show how often changing the grading session changes "
        "the supported-answer result. Adjudication can also concern a single fact or extra claim "
        "without changing the binary supported-answer result. Neither count substitutes for a human audit.",
        table(
            [
                "Study",
                "Model",
                "Reader",
                "Graded answers",
                "First supported",
                "Second supported",
                "Final supported",
                "Changed support between reviewers",
                "Adjudicated",
            ],
            [
                [group, tier, arm, *[v[k] for k in ("n", "first", "second", "final", "disagreement", "adjudicated")]]
                for group, grades in output.items()
                for tier, arms in grades.items()
                for arm, v in arms.items()
            ],
        ),
    ]
    (bank.MAIN / "grade-sensitivity.md").write_text("\n\n".join(body) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", action="store_true")
    plan() if cli.parse_args().plan else main()
