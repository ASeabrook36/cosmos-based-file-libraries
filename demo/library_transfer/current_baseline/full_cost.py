"""Count provider-reported answer and evaluation tokens separately and bound outstanding named work."""

import json
from collections import Counter
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from .sizes import OUT


def usage(items):
    counts = Counter()
    elapsed = []
    for receipt in items:
        counts.update(receipt["usage"])
        elapsed.append(sum(a["elapsedMs"] for a in receipt["attempts"]) / 1000)
    return dict(
        sessions=len(items),
        invocations=sum(len(x["attempts"]) for x in items),
        input=counts["input_tokens"],
        cached=counts["cached_input_tokens"],
        output=counts["output_tokens"],
        reasoning=counts["reasoning_output_tokens"],
        total=counts["input_tokens"] + counts["output_tokens"],
        medianSeconds=round(median(elapsed), 2),
        sumSessionSeconds=round(sum(elapsed), 1),
    )


def run():
    rows = []
    inputs = []
    by_phase = {"answer": [], "review": []}
    for label in ("u1", "u2"):
        root = study.root_for("current-size-" + label)
        review = study.read(root / "reviews.json")
        assert review["answersSHA256"] == study.filehash(root / "answers.json")
        for phase in ("answer", "review"):
            files = sorted((root / "sessions" / phase).rglob("receipt.json"))
            rec = [study.read(p) for p in files]
            assert len(rec) == (len(study.read(root / "answers.json")) if phase == "answer" else len(review["reviews"]))
            by_phase[phase] += rec
            rows.append(dict(stage=label, phase=phase, **usage(rec)))
        inputs.append(
            dict(
                stage=label,
                cards=review["uniqueCases"],
                adjudicated=review["adjudicatedCases"],
                reviewRounds=dict(Counter(x["role"] + 1 for x in review["reviews"])),
            )
        )
    for phase in by_phase:
        rows.append(dict(stage="combined", phase=phase, **usage(by_phase[phase])))
    named = []
    for name in ("scope-b", "scope-c"):
        root = study.root_for("current-size-" + name)
        d, qs = study.verify_seal(root)
        existing = len(list((root / "sessions/answer").rglob("receipt.json")))
        novel = 2 * len(d["models"]) * len(qs)
        # With 48 questions x 4 new cards each the existing four-per-batch scheme yields 48 per judge.
        two = 2 * 4 * ((len(qs) + 3) // 4)
        predicted_third = round(novel * sum(x["adjudicated"] for x in inputs) / sum(x["cards"] for x in inputs) / 4)
        named.append(
            dict(
                stage=name,
                questions=len(qs),
                completedNewAnswers=existing,
                remainingNewAnswers=novel - existing,
                firstTwoReviewSessionsIfAllDistinct=two,
                typicalThirdReviewSessions=predicted_third,
                observedPackingThirdReviewSessions=round(
                    novel * sum(x["reviewRounds"][3] for x in inputs) / sum(x["cards"] for x in inputs)
                ),
            )
        )
    avg_a = mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in by_phase["answer"])
    avg_g = mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in by_phase["review"])
    ans = sum(n["remainingNewAnswers"] for n in named)
    rev = sum(n["firstTwoReviewSessionsIfAllDistinct"] + n["typicalThirdReviewSessions"] for n in named)
    actual_packing = sum(
        n["firstTwoReviewSessionsIfAllDistinct"] + n["observedPackingThirdReviewSessions"] for n in named
    )
    result = dict(
        observed=rows,
        judgeDesign=inputs,
        namedRemaining=named,
        namedProjection=dict(
            answers=ans,
            typicalReviewSessions=rev,
            totalModelSessions=ans + rev,
            estimatedAnswerTokens=round(ans * avg_a),
            estimatedReviewTokens=round(rev * avg_g),
            estimatedTotalTokens=round(ans * avg_a + rev * avg_g),
            observedPackingSessions=ans + actual_packing,
            observedPackingFullTokens=round(ans * avg_a + actual_packing * avg_g),
        ),
    )
    (OUT / "full-native-cost.json").write_text(json.dumps(result, indent=2) + "\n")
    md = [
        "# Included Codex usage for answers and independent review",
        "Values come from the included Codex receipts. Input includes cached tokens. Each serving answer used one "
        "model session and one prebuilt local retrieval packet. Review sessions belong to evaluation. Sum-session "
        "time includes overlapping work. Local retrieval timing was measured independently of answer generation.",
        table(
            [
                "Sample",
                "Phase",
                "Sessions",
                "Invocations",
                "Input",
                "Cached input",
                "Output",
                "Full tokens",
                "Median seconds",
                "Sum of session seconds",
            ],
            [
                [
                    r["stage"],
                    r["phase"],
                    r["sessions"],
                    r["invocations"],
                    r["input"],
                    r["cached"],
                    r["output"],
                    r["total"],
                    r["medianSeconds"],
                    r["sumSessionSeconds"],
                ]
                for r in rows
            ],
        ),
        "The held named-file trials have " + str(ans) + " answer sessions outstanding. If all new cases are distinct, "
        "their first two reviewers require "
        + str(sum(n["firstTwoReviewSessionsIfAllDistinct"] for n in named))
        + " batches. Scaling the observed adjudication rate and full-turn usage gives about "
        + str(ans + rev)
        + " total sessions and "
        + f"{result['namedProjection']['estimatedTotalTokens']:,}"
        + " full tokens under ideal four-card adjudication batches. Reusing the observed adjudication packing gives "
        + str(ans + actual_packing)
        + " sessions and "
        + f"{result['namedProjection']['observedPackingFullTokens']:,}"
        + " full tokens. These are planning estimates. Provider quota percentages do not have a verified constant "
        "conversion to full tokens. The potential claim concerns within-named-file performance on two 48-question "
        "libraries. Only B has an already verified matched ordinary 425-neighbor answer reference.",
    ]
    (OUT / "full-native-cost.md").write_text("\n\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    run()
