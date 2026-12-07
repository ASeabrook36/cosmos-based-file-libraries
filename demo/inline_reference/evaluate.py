"""Compare automatic and on-demand reference delivery with frozen source and answer keys."""

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import tiktoken

from demo.reference_follow.evaluate import facts_interval
from demo.structure_visibility.score_trial import SourceKey, canonical, digest, load, score_trace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture"
TRIAL = ROOT / "records/local-inline-reference-trials-20261204.json"
SCORES = ROOT / "records/local-inline-reference-scores-20261204.json"
GRADES = ROOT / "records/local-inline-reference-answer-review-20261204.json"
ARMS = ("follow", "inline")
WORK = Path("/private/tmp/fli-inline-reference-20261204")


def delta(pairs, metric):
    left = [metric(a) for a, _ in pairs]
    right = [metric(b) for _, b in pairs]
    diff = [y - x for x, y in zip(left, right, strict=True)]
    return {
        "pairs": len(pairs),
        "followSum": sum(left),
        "inlineSum": sum(right),
        "followMedian": median(left) if left else None,
        "inlineMedian": median(right) if right else None,
        "medianPairedChange": median(diff) if diff else None,
        "inlineLower": sum(v < 0 for v in diff),
        "equal": diff.count(0),
        "inlineHigher": sum(v > 0 for v in diff),
    }


def score(record):
    key = SourceKey(FIXTURE)
    enc = tiktoken.get_encoding("cl100k_base")
    rows = []
    grouped = defaultdict(dict)
    for trace in record["trials"]:
        row = score_trace(key, trace, enc)
        for obs in trace["observations"]:
            for span in obs["packet"]["evidence"]:
                doc, lo, hi = span["document"], span["start_line"], span["end_line"]
                assert "\n".join(key.lines[doc][lo - 1 : hi]) in obs["packet"]["view"], (doc, lo, hi)
        row.update(
            status=trace["status"],
            actions=dict(Counter(o["name"] for o in trace["observations"][1:])),
            modelDecisions=len(trace["decisions"]),
            promptTokens=sum(d["promptTokens"] * len(d["attempts"]) for d in trace["decisions"]),
        )
        assert row["arm"] not in grouped[row["id"], row["repeat"]]
        grouped[row["id"], row["repeat"]][row["arm"]] = row
        rows.append(row)
    pairs = [(pair["follow"], pair["inline"]) for pair in grouped.values() if pair.keys() == set(ARMS)]
    raw_incomplete = []
    outcomes = Counter()
    for a, b in pairs:
        assert set(a["history"][0]["covered"]) <= set(b["history"][0]["covered"])
        if len(a["history"][0]["covered"]) < a["requiredClaims"]:
            raw_incomplete.append((a, b))
        outcome = {
            (True, True): "both",
            (True, False): "followOnly",
            (False, True): "inlineOnly",
            (False, False): "neither",
        }[a["complete"], b["complete"]]
        outcomes[outcome] += 1
    both = [(a, b) for a, b in pairs if a["complete"] and b["complete"]]
    hard_both = [(a, b) for a, b in raw_incomplete if a["complete"] and b["complete"]]
    arms = {}
    for arm in ARMS:
        runs = [r for r in rows if r["arm"] == arm]
        firsts = [r["firstComplete"] for r in runs if r["complete"]]
        actions = Counter()
        for r in runs:
            actions.update(r["actions"])
        arms[arm] = {
            "runs": len(runs),
            "complete": len(firsts),
            "atOpening": sum(f["step"] == 0 for f in firsts),
            "completeWhenRawOpeningIncomplete": sum(pair[ARMS.index(arm)]["complete"] for pair in raw_incomplete),
            "claimsReceived": sum(r["finalClaimCoverage"] for r in runs),
            "claimsRequired": sum(r["requiredClaims"] for r in runs),
            "withinTenSecondsAnd30kToRequest": sum(
                f["elapsedMs"] <= 10000 and f["providerTokensToIssue"] <= 30000 for f in firsts
            ),
            "actions": dict(actions),
        }
    time_to_evidence = {}
    for label, cohort in [("bothComplete", both), ("ordinaryOpeningIncompleteAndBothComplete", hard_both)]:
        time_to_evidence[label] = {
            field: delta(cohort, lambda row, f=field: row["firstComplete"][f])
            for field in ["elapsedMs", "step", "providerTokensToIssue", "viewTokensDelivered"]
        }
        processed = [
            (a, b)
            for a, b in cohort
            if all(r["firstComplete"]["providerTokensThroughProcessing"] is not None for r in (a, b))
        ]
        time_to_evidence[label]["providerTokensThroughProcessing"] = delta(
            processed, lambda r: r["firstComplete"]["providerTokensThroughProcessing"]
        )
    return {
        "trialsSHA256": digest(canonical(record)),
        "arms": arms,
        "pairedOutcomes": dict(outcomes),
        "pairs": len(pairs),
        "ordinaryOpeningIncompletePairs": len(raw_incomplete),
        "recallDifferenceQuestionBootstrap95Points": facts_interval(pairs),
        "timeToEvidence": time_to_evidence,
        "allSessions": {
            field: delta(pairs, lambda r, f=field: r[f])
            for field in [
                "sessionMs",
                "sessionTokens",
                "inputTokens",
                "cachedInputTokens",
                "outputTokens",
                "followups",
                "modelDecisions",
                "viewTokens",
                "promptTokens",
            ]
        },
        "openingDisplayTokens": delta(pairs, lambda r: r["history"][0]["viewTokensDelivered"]),
        "rows": rows,
    }


def review(record, launch, workers, verify_raw):
    sys.path.insert(0, str(HERE.parent / "structure_visibility"))
    import review_answers as reviewer

    folder = WORK / "blind-review"
    if launch:
        reviewer.live.qc.check_login()
        (folder / "neutral").mkdir(parents=True, exist_ok=True)
    receipts = None
    if not launch and not verify_raw:
        receipts = {(r["role"], tuple(r["ids"])): r["receipt"] for r in load(GRADES)["reviews"]}
    return reviewer.run(record, FIXTURE, folder, launch, workers, receipts)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["score", "answers"])
    cli.add_argument("--write", action="store_true", help="Write the deterministic source score")
    cli.add_argument("--run", action="store_true", help="Launch blinded answer grading on included Codex quota")
    cli.add_argument(
        "--raw", action="store_true", help="Verify the saved answer grades against the original local model event files"
    )
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    opts = cli.parse_args()
    record = load(TRIAL)
    if opts.stage == "score":
        result = score(record)
        target = SCORES
        save = opts.write
        print(result["arms"], result["pairedOutcomes"])
    else:
        result = review(record, opts.run, opts.workers, opts.raw)
        target = GRADES
        save = opts.run
        print({a: sum(r["pass"] for r in result["rows"] if r["arm"] == a) for a in ARMS})
    if save:
        from demo.structure_visibility.run_trial import qc

        qc.save(target, result)
    else:
        assert load(target) == result


if __name__ == "__main__":
    main()
