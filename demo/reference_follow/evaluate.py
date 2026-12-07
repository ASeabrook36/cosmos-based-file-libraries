"""Score the recorded reference-following comparison and independently grade its final answers."""

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import tiktoken

from demo.structure_visibility.score_trial import SourceKey, canonical, load, score_trace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture"
PREFIX = ROOT / "records/local-reference-follow"
TRIAL = PREFIX.with_name(PREFIX.name + "-trials-20261204.json")
SCORES = PREFIX.with_name(PREFIX.name + "-scores-20261204.json")
ANSWERS = PREFIX.with_name(PREFIX.name + "-answer-review-20261204.json")
ARMS = ("current", "follow")


def compare(pairs, value):
    current = [value(a) for a, _ in pairs]
    follow = [value(b) for _, b in pairs]
    changes = [b - a for a, b in zip(current, follow, strict=True)]
    return {
        "pairs": len(pairs),
        "currentTotal": sum(current),
        "followTotal": sum(follow),
        "currentMedian": median(current) if current else None,
        "followMedian": median(follow) if follow else None,
        "medianPairedChange": median(changes) if changes else None,
        "followLower": sum(d < 0 for d in changes),
        "equal": changes.count(0),
        "followHigher": sum(d > 0 for d in changes),
    }


def facts_interval(pairs):
    rng = random.Random(20261204)
    changes = defaultdict(list)
    for a, b in pairs:
        changes[a["id"]].append(int(b["complete"]) - int(a["complete"]))
    if not changes:
        return None
    effects = [mean(values) for values in changes.values()]
    draws = sorted(mean(rng.choices(effects, k=len(effects))) for _ in range(5000))
    return [round(draws[i] * 100, 2) for i in (124, 4874)]


def score(record, fixture=FIXTURE):
    enc = tiktoken.get_encoding("cl100k_base")
    source = SourceKey(fixture)
    by_question = {q["id"]: q for q in load(fixture / "evaluation/questions.json")}
    rows = []
    paired = defaultdict(dict)
    for trace in record["trials"]:
        r = score_trace(source, trace, enc)
        r["kind"] = by_question[r["id"]]["kind"]
        r["status"] = trace["status"]
        r["actions"] = dict(Counter(o["name"] for o in trace["observations"][1:]))
        r["followUses"] = []
        for i, obs in enumerate(trace["observations"]):
            for span in obs["packet"]["evidence"]:
                doc, lo, hi = span["document"], span["start_line"], span["end_line"]
                original = "\n".join(source.lines[doc][lo - 1 : hi])
                assert original in obs["packet"]["view"], (r["id"], i, doc, lo, hi)
            if obs["name"] == "follow_reference":
                gain = set(r["history"][i]["covered"]) - set(r["history"][i - 1]["covered"])
                r["followUses"].append(
                    {"step": i, "returnedEvidence": bool(obs["packet"]["evidence"]), "newGoldClaims": sorted(gain)}
                )
        r["submittedPromptTokens"] = sum(d["promptTokens"] * len(d["attempts"]) for d in trace["decisions"])
        r["modelDecisions"] = len(trace["decisions"])
        assert r["arm"] not in paired[r["id"], r["repeat"]]
        paired[r["id"], r["repeat"]][r["arm"]] = r
        rows.append(r)
    matches = [(p["current"], p["follow"]) for p in paired.values() if p.keys() == set(ARMS)]
    hard = []
    outcomes = Counter()
    for a, b in matches:
        assert a["history"][0]["covered"] == b["history"][0]["covered"]
        outcomes[
            "both"
            if a["complete"] and b["complete"]
            else "currentOnly"
            if a["complete"]
            else "followOnly"
            if b["complete"]
            else "neither"
        ] += 1
        if len(a["history"][0]["covered"]) < a["requiredClaims"]:
            hard.append((a, b))
    succeeded = [(a, b) for a, b in hard if a["complete"] and b["complete"]]
    arms = {}
    for arm in ARMS:
        sample = [r for r in rows if r["arm"] == arm]
        firsts = [r["firstComplete"] for r in sample if r["complete"]]
        uses = [use for r in sample for use in r["followUses"]]
        actions = Counter()
        for r in sample:
            actions.update(r["actions"])
        arms[arm] = {
            "runs": len(sample),
            "allEvidence": len(firsts),
            "allAtOpening": sum(f["step"] == 0 for f in firsts),
            "allAfterFollowup": sum(f["step"] > 0 for f in firsts),
            "claimsDelivered": sum(r["finalClaimCoverage"] for r in sample),
            "claimsRequired": sum(r["requiredClaims"] for r in sample),
            "actions": actions,
            "followCallsReturningEvidence": sum(x["returnedEvidence"] for x in uses),
            "followCallsAddingRequiredEvidence": sum(bool(x["newGoldClaims"]) for x in uses),
            "evidenceWithinSeconds": {str(n): sum(f["elapsedMs"] <= 1000 * n for f in firsts) for n in (10, 20, 30)},
            "evidenceWithinTokens": {
                str(n): sum(f["providerTokensToIssue"] <= n for f in firsts) for n in (30000, 60000)
            },
        }
    return {
        "trialSHA256": hashlib.sha256(canonical(record)).hexdigest(),
        "goldSHA256": hashlib.sha256((fixture / "evaluation/gold.json").read_bytes()).hexdigest(),
        "arms": arms,
        "pairedOutcomes": outcomes,
        "questionBootstrap95Points": facts_interval(matches),
        "pairs": len(matches),
        "incompleteOpeningPairs": len(hard),
        "completeInBothAfterFollowup": {
            k: compare(succeeded, lambda r, key=k: r["firstComplete"][key])
            for k in ("step", "elapsedMs", "providerTokensToIssue", "viewTokensDelivered")
        },
        "matchedSuccessPairs": [{"id": a["id"], "repeat": a["repeat"]} for a, _ in succeeded],
        "wholeSessions": {
            k: compare(matches, lambda r, key=k: r[key])
            for k in (
                "sessionMs",
                "sessionTokens",
                "inputTokens",
                "cachedInputTokens",
                "outputTokens",
                "submittedPromptTokens",
                "viewTokens",
                "followups",
                "modelDecisions",
            )
        },
        "rows": rows,
    }


def reviewed(record, work, run, workers):
    import sys

    # The existing blind-grading module loads its immutable CLI and scoring siblings by local import.
    sys.path.insert(0, str(HERE.parent / "structure_visibility"))
    from review_answers import run as blind_review
    from run_trial import qc

    published = None
    if run:
        qc.check_login()
        (work / "neutral").mkdir(parents=True, exist_ok=True)
    else:
        published = {(r["role"], tuple(r["ids"])): r["receipt"] for r in load(ANSWERS)["reviews"]}
    return blind_review(record, FIXTURE, work, run, workers, published)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("score", "answers"))
    cli.add_argument("--write", action="store_true", help="Produce the deterministic score file")
    cli.add_argument("--run", action="store_true", help="Launch missing blinded answer grades on included Codex quota")
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    cli.add_argument("--work", type=Path, default=Path("/private/tmp/fli-reference-follow-20261204/blind-review"))
    opts = cli.parse_args()
    record = load(TRIAL)
    if opts.stage == "score":
        target = SCORES
        result = score(record)
        write = opts.write
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
    else:
        target = ANSWERS
        result = reviewed(record, opts.work, opts.run, opts.workers)
        write = opts.run
        print({arm: sum(r["pass"] for r in result["rows"] if r["arm"] == arm) for arm in ARMS})
    if write:
        target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    else:
        assert load(target) == result


if __name__ == "__main__":
    main()
