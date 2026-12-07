"""Measure repeatability from independently collected financial control answers with byte-identical prompts."""

from collections import Counter

import study

from demo.library_transfer.analysis import paired


def main():
    out = study.root_for("native-financial-rows")
    design, qs = study.verify_seal(out)
    owners = {p["id"]: p["document"] for p in study.read(study.ROOT / design["fixture"] / "sample.json")["rows"]}
    bases = ["table_first160", "table_first900"]
    answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(out / "answers.json")}
    grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    pairs = {}
    prompt_groups = []
    agreement = Counter()
    for tier in design["models"]:
        for qid, q in qs.items():
            left, right = [answers[tier, qid, arm] for arm in bases]
            if left["promptSHA256"] != right["promptSHA256"]:
                continue
            assert q[bases[0]]["text"] == q[bases[1]]["text"] and left["thread"] != right["thread"]
            a, b = [grades[tier, qid, arm] for arm in bases]
            agreement["sameAnswerText"] += left["answer"] == right["answer"]
            agreement["sameFullySupportedDecision"] += a["supported"] == b["supported"]
            agreement["sameCorrectDecision"] += a["correct"] == b["correct"]
            pairs[tier, qid] = {arm: {**grades[tier, qid, arm], "genre": q["genre"]} for arm in bases}
            prompt_groups.append(dict(id=qid, tier=tier, promptSHA256=left["promptSHA256"]))
    assert len(pairs) == 26
    result = dict(
        observedIndependentAnswerPairs=len(pairs),
        agreements=dict(agreement),
        supported={a: sum(z[a]["supported"] for z in pairs.values()) for a in bases},
        comparison=paired(pairs, *bases, owners),
        matchingPromptReceipts=prompt_groups,
        answersSHA256=study.filehash(out / "answers.json"),
        reviewsSHA256=study.filehash(out / "reviews.json"),
        interpretation=(
            "The 13 original tables fitting both caps exposed the same byte-identical prompt to separate model "
            "sessions. Differences here measure answer/grading variability on these sampled cases."
        ),
    )
    study.write_once(out / "identical-prompt-repeatability.json", result)
    print(result["agreements"], result["supported"])


if __name__ == "__main__":
    main()
