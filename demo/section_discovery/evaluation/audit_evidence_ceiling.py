"""Verify every annotated-evidence answer, judge receipt, and decision prompt against the freeze."""

import argparse
from collections import Counter
from pathlib import Path

from quota_cli import digest, encode, load, save
from run_pilot import answer_schema, check_source_values, opaque, slug
from run_source_context import JUDGE, MODELS, PROMPT, configure_model
from score_pilot import verification_receipts

BASE = Path(__file__).resolve().parents[3]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ["scorecard", "work", "intake", "output"]:
        p.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()
    study = load(a.scorecard)
    assert study["freeze"] == load(a.work / "freeze.json")
    metrics = {m: Counter() for m in MODELS}
    receipts = {}
    still_missed = {m: [] for m in MODELS}
    selected = {}
    for cohort, info in study["freeze"]["cohorts"].items():
        sensitivity = load(BASE / "records" / f"local-context-{cohort}-contiguous-20261203.json")
        assert info["scorecardSHA256"] == sensitivity["primarySHA256"]
        for model in MODELS:
            vals = [r for r in sensitivity["trials"] if r["model"] == model]
            never = {q for q in info["cases"] if not any(r["pass"] for r in vals if r["id"] == q)}
            still_missed[model].extend(sorted(never))
            root = a.work / cohort / model
            configure_model(model)
            decisions = verification_receipts(root / "ceiling-decisions")
            configure_model(JUDGE)
            receipts[cohort, model] = {"answerCalls": decisions, "reviewCalls": verification_receipts(root / "reviews")}
            for r in (r for r in study["trials"] if r["cohort"] == cohort and r["model"] == model):
                q = r["id"]
                spec = info["cases"][q]
                qkey = q, "annotated", r["repeat"]
                original = load(root / "answers" / (slug(qkey) + ".json"))
                assert original["answer"] == r["answer"] and len(original["observations"]) == 1
                packet = original["observations"][0]
                assert set(packet) == {"name", "arguments", "result"} and packet["arguments"] == {
                    "query": spec["question"]
                }
                assert packet["result"] == {"kind": "passages", "sources": spec["sourceRows"]}
                assert digest(encode(spec["sourceRows"]).encode()) == spec["sourcePacketSHA256"]
                check_source_values(spec["sourceRows"], a.intake / cohort / "corpus")
                history = {
                    "question": spec["question"],
                    "observations": [packet],
                    "tools": [],
                    "remainingFollowupCalls": 0,
                }
                folder = root / "ceiling-decisions" / slug(qkey)
                assert (folder / "input.txt").read_text() == PROMPT + "\n" + encode(history)
                assert load(folder / "schema.json") == answer_schema([])
                final = load(root / "reviews" / opaque(qkey) / "final.json")
                assert final["pass"] == r["pass"] and final["grade"] == r["grade"]
                metrics[model]["verifiedDecisionAndGradingTrials"] += 1
                if q in never:
                    metrics[model]["previouslyMissedAfterContinuousCitationTrials"] += 1
                    metrics[model]["strictPassesOnThoseCases"] += r["pass"]
                    metrics[model]["allRequestedFactsCorrectOnThoseCases"] += all(
                        c["correct"] for c in r["grade"]["claims"]
                    )
                selected.setdefault((cohort, q, model), []).append(r["pass"])
    out = {
        "ceilingScorecardSHA256": digest(a.scorecard.read_bytes()),
        "metrics": metrics,
        "previouslyAlwaysMissedAfterContinuousCitationByModel": still_missed,
        "configurationReceipts": {c + "/" + m: v for (c, m), v in receipts.items()},
        "passesPerTwoTrials": {c + "/" + q + "/" + m: sum(v) for (c, q, m), v in selected.items()},
    }
    save(a.output, out)
    print(encode(metrics))


if __name__ == "__main__":
    main()
