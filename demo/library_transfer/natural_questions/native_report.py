"""Replay complete native trials and separate answerable, article-null and alternate targets."""

import re
from collections import Counter
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.score import interval

from . import native, prepare

OUT = prepare.OUT
FORMS = {"abstention", "substantive answer", "mixed or indeterminate"}


def mentions(answer, targets):
    # This measures literal agreement only. Blind graders decide whether paraphrases and unlisted answers are valid.
    line = " " + prepare.norm(re.sub(r"\[[^\]]*?\.md[^\]]*\]", " ", answer)) + " "
    distinct = list(dict.fromkeys(tuple(z) for z in targets))
    return [i for i, parts in enumerate(distinct) if all(" " + prepare.norm(part) + " " in line for part in parts)]


def verify(panel):
    name = native.stage(panel)
    root = study.root_for(name)
    assert (root / "quota-guard.json").is_file()
    design, packets = study.verify_seal(root)
    with study.context(root, name):
        study.answers(root, name, False, 2)
        study.grades(root, False, 2)
    questions = {q["id"]: q for q in native.reserved(panel)}
    raw = {(r["tier"], r["id"], r["arm"]): r for r in study.read(root / "answers.json")}
    review = study.read(root / "reviews.json")
    rows = []
    for g in review["rows"]:
        q = questions[g["id"]]
        a = raw[g["tier"], q["id"], g["arm"]]
        terms = {tuple(v) for v in q["targets"]}
        u = a["usage"]
        rows.append(
            dict(
                panel=panel,
                id=q["id"],
                question=q["question"],
                targetFile=q["document"],
                category=q["category"],
                yesNo=q["yesNo"],
                acceptedAlternatives=len(terms),
                citedAlternativeMatches=mentions(a["answer"], q["targets"]),
                answer=a["answer"],
                tier=g["tier"],
                arm=g["arm"],
                correct=g["correct"],
                supported=g["supported"],
                reason=g["reason"],
                nullFormId=prepare.h(q["id"] + "\n" + a["answer"])[:20] if q["category"] == "null" else None,
                sources=packets[q["id"]][g["arm"]]["tokens"],
                input=u["input_tokens"],
                cached=u["cached_input_tokens"],
                output=u["output_tokens"],
                full=u["input_tokens"] + u["output_tokens"],
                milliseconds=a["elapsedMs"],
            )
        )
    assert len(rows) == len(questions) * 2 * len(design["arms"])
    return rows


def report():
    choice = native.gate()
    root = OUT / "native-results"
    root.mkdir(exist_ok=True)
    if not choice["promoted"]:
        assert not any(list((study.root_for(native.stage(p)) / "sessions").rglob("receipt.json")) for p in "AB")
        (root / "readout.md").write_text(
            "# Natural Questions native promotion decision\n\n"
            "Neither structural reader passed the frozen source improvement threshold in both libraries under "
            "a common configuration. The prespecified reserve contains 48 short or yes/no and eight article-null "
            "questions. The experiment made zero answer or grading calls.\n"
        )
        return
    if not all((study.root_for(native.stage(p)) / "quota-guard.json").exists() for p in "AB"):
        raise RuntimeError("Waiting for both complete metered answer panels")
    data = [r for p in "AB" for r in verify(p)]
    study.write_once(root / "rows.json", data)
    costs = {}
    for panel in "AB":
        home = study.root_for(native.stage(panel))
        for phase in ("answer", "review"):
            records = [study.read(p) for p in (home / "sessions" / phase).rglob("receipt.json")]
            count = Counter()
            for rec in records:
                count.update(rec["usage"])
                count["attempts"] += len(rec["attempts"])
            costs[f"{panel}/{phase}"] = dict(sessions=len(records), **count)
    shape_key = "matchedSectionSizes" if choice["method"] == "sections" else "matchedBlockSizes"
    shapes = study.read(OUT / "outcomes.json")["shapes"]
    forms = {
        r["nullFormId"]: dict(case=r["nullFormId"], question=r["question"], answer=r["answer"])
        for r in data
        if r["category"] == "null"
    }
    study.write_once(root / "null-form-worksheet.json", [forms[k] for k in sorted(forms)])
    path = root / "null-forms.json"
    labels = study.read(path) if path.exists() else {}
    if labels:
        assert labels.keys() == forms.keys() and set(labels.values()) <= FORMS
    summaries = []
    comparisons = []
    for group in (
        "all",
        "A",
        "B",
        "short/yes-no",
        "unanimous null",
        "yes/no",
        "multiple alternatives",
        "one alternative",
    ):
        mask = {
            "all": lambda r: True,
            "A": lambda r: r["panel"] == "A",
            "B": lambda r: r["panel"] == "B",
            "short/yes-no": lambda r: r["category"] == "short",
            "unanimous null": lambda r: r["category"] == "null",
            "yes/no": lambda r: r["yesNo"],
            "multiple alternatives": lambda r: r["acceptedAlternatives"] > 1,
            "one alternative": lambda r: r["acceptedAlternatives"] == 1,
        }[group]
        for tier in ("luna", "sol"):
            candidate = {r["id"]: r for r in data if r["tier"] == tier and r["arm"] == choice["method"] and mask(r)}
            for arm in choice["arms"]:
                g = [r for r in data if r["tier"] == tier and r["arm"] == arm and mask(r)]
                assert len(g) == len(candidate)
                if not g:
                    continue
                summaries.append(
                    dict(
                        group=group,
                        tier=tier,
                        arm=arm,
                        n=len(g),
                        correct=sum(r["correct"] for r in g),
                        supported=sum(r["supported"] for r in g),
                        meanSource=round(mean(r["sources"] for r in g), 1),
                        meanFull=round(mean(r["full"] for r in g), 1),
                        cached=sum(r["cached"] for r in g),
                        input=sum(r["input"] for r in g),
                        output=sum(r["output"] for r in g),
                        medianSeconds=round(median(r["milliseconds"] for r in g) / 1000, 2),
                        supportedNotVerbatim=sum(
                            r["supported"] and r["category"] == "short" and not r["citedAlternativeMatches"] for r in g
                        ),
                        supportedNonFirst=sum(
                            r["supported"]
                            and bool(r["citedAlternativeMatches"])
                            and 0 not in r["citedAlternativeMatches"]
                            for r in g
                        ),
                        creditedNullForms=dict(
                            Counter(
                                labels.get(r["nullFormId"], "pending form review")
                                for r in g
                                if r["category"] == "null" and r["supported"]
                            )
                        ),
                    )
                )
                if arm == choice["method"]:
                    continue
                d = [int(candidate[r["id"]]["supported"]) - int(r["supported"]) for r in g]
                comparisons.append(
                    dict(
                        group=group,
                        tier=tier,
                        control=arm,
                        n=len(g),
                        wins=d.count(1),
                        losses=d.count(-1),
                        netPP=round(100 * mean(d), 2),
                        interval=interval(d),
                        meanFullTokenDelta=round(mean(candidate[r["id"]]["full"] - r["full"] for r in g), 1),
                        medianPairedSeconds=round(
                            median(candidate[r["id"]]["milliseconds"] - r["milliseconds"] for r in g) / 1000, 2
                        ),
                    )
                )
    suffix = "" if labels else "-awaiting-null-forms"
    study.write_once(
        root / ("summary" + suffix + ".json"),
        dict(choice=choice, arms=summaries, paired=comparisons, costs=costs, shapes=shapes),
    )
    md = [
        "# Fully supported answers on Natural Questions",
        f"The replicated gate selected {choice['method']} under {choice['scope']} scope and a {choice['cap']}-token "
        f"allowance. It competed with {choice['shifted']}, {choice['pure']}, and nearby. The samples comprise two "
        "source-disjoint 128-article libraries. Each question has a different original article. A total of 448 "
        "independent answer sessions fed blinded dual review and disagreement adjudication.",
        f"The relocated control matched the genuine reader’s full multiset of character lengths in "
        f"{shapes['A'][shape_key]}/128 articles in A and {shapes['B'][shape_key]}/128 in B.",
        table(
            [
                "Group",
                "Model",
                "Reader",
                "Correct",
                "Fully supported",
                "Mean source tokens",
                "Mean all tokens",
                "Median answer sec",
            ],
            [
                [
                    r["group"],
                    r["tier"],
                    r["arm"],
                    f"{r['correct']}/{r['n']}",
                    f"{r['supported']}/{r['n']}",
                    r["meanSource"],
                    r["meanFull"],
                    r["medianSeconds"],
                ]
                for r in summaries
                if r["group"] in ("all", "short/yes-no", "unanimous null")
            ],
        ),
        table(
            [
                "Model",
                "Compared reader",
                "Gain/loss",
                "Net pp [95% by article]",
                "Mean total token change",
                "Median paired sec change",
            ],
            [
                [
                    r["tier"],
                    r["control"],
                    f"{r['wins']}/{r['losses']}",
                    f"{r['netPP']} {r['interval']}",
                    r["meanFullTokenDelta"],
                    r["medianPairedSeconds"],
                ]
                for r in comparisons
                if r["group"] == "all"
            ],
        ),
        "The unanimously null group refers to the five annotators for the designated article. A fully grounded answer "
        "from another visible passage could still earn credit. Forms are assessed using the question and answer, "
        "with reader identity, model and grades withheld. Any indeterminate forms stay separate.",
        table(
            [
                "Model",
                "Reader",
                "Supported article-null answers by form",
                "Supported positive without a literal key match",
                "Supported positive matching a later but not first alternative",
            ],
            [
                [r["tier"], r["arm"], str(r["creditedNullForms"]), r["supportedNotVerbatim"], r["supportedNonFirst"]]
                for r in summaries
                if r["group"] == "all"
            ],
        ),
        "A positive answer without a literal match can be an equivalent phrasing. The blind judges determine support. "
        "Timing starts at the native model call. Frozen source packets do not include per-query local search timings.",
        "## Included-subscription usage",
        table(
            ["Panel and phase", "Sessions", "Attempts", "Input", "Cached input", "Output"],
            [
                [k, z["sessions"], z["attempts"], z["input_tokens"], z["cached_input_tokens"], z["output_tokens"]]
                for k, z in costs.items()
            ],
        ),
    ]
    (root / ("readout" + suffix + ".md")).write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    report()
