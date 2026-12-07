"""Test whether learning one reading choice per known family transfers to the other library."""

from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.eval.interactive_transfer_report import source_clusters


def load_stage(name, panel):
    p = study.root_for(name)
    design, packets = study.verify_seal(p)
    review = study.read(p / "reviews.json")
    assert study.filehash(p / "answers.json") == review["answersSHA256"]
    grades = {(g["id"], g["tier"], g["arm"]): g for g in review["rows"]}
    if name.startswith("interactive"):
        fixture = study.ROOT / design["fixture"]
        clusters = source_clusters(study.read(fixture / "gold.json"), fixture)
    else:
        keys = study.read(study.RECORDS / "mixed-relationships" / panel / "eval/gold.json")
        clusters = {q["id"]: q["sourceDocument"] for q in keys}
    entries = {}
    for a in study.read(p / "answers.json"):
        qid, t, arm = a["id"], a["tier"], a["arm"]
        verdict = grades.pop((qid, t, arm))
        row = entries.setdefault((t, qid), {})
        assert arm not in row
        row[arm] = dict(
            genre=packets[qid]["genre"],
            supported=verdict["supported"],
            correct=verdict["correct"],
            elapsedSeconds=a["elapsedMs"] / 1000,
            tokens=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
            reads=a.get("followupCalls", 0),
        )
    assert not grades and len(entries) == len(packets) * len(design["models"])
    seals = {part: study.filehash(p / part) for part in ("freeze.json", "answers.json", "reviews.json")}
    return entries, clusters, seals


def choose(data, arms):
    # Fit across both model tiers together. The order breaks ties in favor of conventional passages.
    return max(arms, key=lambda arm: sum(row[arm]["supported"] for row in data))


def by_genre(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["flat"]["genre"]].append(row)
    return grouped


def totals(rows):
    return dict(
        n=len(rows),
        supported=sum(row["supported"] for row in rows),
        correct=sum(row["correct"] for row in rows),
        meanGrossTokens=mean(row["tokens"] for row in rows),
        medianAnswerSeconds=median(row["elapsedSeconds"] for row in rows),
        totalFollowupCalls=sum(row["reads"] for row in rows),
    )


def transfer(stages, arms):
    all_rows, clusters, seals, folds = {}, {}, {}, {}
    loaded = {}
    for panel, name in stages.items():
        by_case, origins, seals[panel] = load_stage(name, panel)
        assert not (set(clusters) & set(origins)) and not (set(all_rows) & set(by_case))
        clusters.update(origins)
        loaded[panel] = by_case
        all_rows.update(by_case)
    assert all(set(row) == set(arms) for row in all_rows.values())
    pooled = by_genre(all_rows.values())
    upper = {g: choose(rows, arms) for g, rows in pooled.items()}
    evaluations = {}
    for held, rows in loaded.items():
        train = next(train for panel, train in loaded.items() if panel != held)
        training = by_genre(train.values())
        assert set(training) == set(pooled) == set(by_genre(rows.values()))
        policy = {g: choose(rs, arms) for g, rs in training.items()}
        common = choose(train.values(), arms)
        matched = {}
        for key, row in rows.items():
            g = row["flat"]["genre"]
            matched[key] = {**row, "family": row[policy[g]], "global": row[common], "inSampleUpper": row[upper[g]]}
        folds[held] = dict(
            learned=policy,
            globalChoice=common,
            fullySupported={
                a: sum(row[a]["supported"] for row in matched.values()) for a in (*arms, "family", "global")
            },
        )
        evaluations.update(matched)
    return dict(
        snapshots=seals,
        arms=list(arms),
        folds=folds,
        upperInSampleChoices=upper,
        totals={a: totals([v[a] for v in evaluations.values()]) for a in (*arms, "family", "global", "inSampleUpper")},
        familyVs={a: paired(evaluations, a, "family", clusters) for a in (*arms, "global")},
    )


def main():
    studies = {
        "interactive": transfer({"B": "interactive-b", "C": "interactive-c"}, ("flat", "nearby", "structure")),
        "wholeLibrary": transfer(
            {p: "mixed-relationships-library-" + p.lower() for p in "AB"}, ("flat", "nearby", "guarded")
        ),
    }
    study.write_once(
        study.RECORDS / "family-routing-transfer.json",
        dict(
            design=(
                "Retrospective symmetric held-library transfer. Assume a perfect genre label for the "
                "intended source, which is optimistic for unscoped queries. Learn one choice per family "
                "using blinded supported-answer counts for both models in the opposite library. Ties "
                "prefer flat, then nearby, then the structured arm. The global choice uses the same "
                "training answers without family labels. The in-sample upper bound deliberately uses both "
                "libraries' outcomes. Intervals condition on the fitted policies and do not include "
                "training variability. Times and tokens come from the selected original episodes. "
                "Classification overhead is excluded."
            ),
            studies=studies,
        ),
    )
    for name, outcomes in studies.items():
        print(name, {k: v["supported"] for k, v in outcomes["totals"].items()})


if __name__ == "__main__":
    main()
