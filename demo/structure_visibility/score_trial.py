"""Audit delivery of the frozen source evidence and compare within-question agent trajectories."""

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

import tiktoken

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = HERE / "fixture"
RECORD = ROOT / "records/local-structure-visibility-trials-20261204.json"
SCORES = ROOT / "records/local-structure-visibility-scores-20261204.json"
LONG_RECORD = ROOT / "records/local-structure-visibility-long-trials-20261204.json"
LONG_SCORES = ROOT / "records/local-structure-visibility-long-scores-20261204.json"
ARMS = ("flat", "structure")


def load(path):
    return json.loads(path.read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


class SourceKey:
    def __init__(self, folder=FIXTURE):
        self.lines = {}
        self.hashes = {}
        for p in (folder / "corpus").glob("*.md"):
            raw = p.read_bytes()
            self.hashes[p.name] = digest(raw)
            self.lines[p.name] = raw.decode().splitlines()
        self.claims = {}
        for q in load(folder / "evaluation/gold.json"):
            claims = {}
            for c in q["claims"]:
                options = []
                for spans in c["alternatives"]:
                    needed = set()
                    for s in spans:
                        doc, lo, hi = s["document"], s["start_line"], s["end_line"]
                        assert 1 <= lo <= hi <= len(self.lines[doc])
                        assert "\n".join(self.lines[doc][lo - 1 : hi]) == s["quote"]
                        needed.update((doc, n) for n in range(lo, hi + 1))
                    assert needed
                    options.append(needed)
                assert options and c["id"] not in claims
                claims[c["id"]] = options
            assert claims and q["id"] not in self.claims
            self.claims[q["id"]] = claims

    def delivered(self, packet):
        acc = set()
        for span in packet["evidence"]:
            doc, lo, hi = span["document"], span["start_line"], span["end_line"]
            assert span["source_sha256"] == self.hashes[doc] and 1 <= lo <= hi <= len(self.lines[doc])
            for n in range(lo, hi + 1):
                line = self.lines[doc][n - 1]
                assert line in packet["view"], (doc, n, "marked as delivered without its original text")
                acc.add((doc, n))
        return acc


def total_tokens(usage):
    return usage.get("input_tokens", 0) + usage.get("output_tokens", 0)


def score_trace(key, t, encoding):
    claims = key.claims[t["id"]]
    seen = set()
    history = []
    first = None
    view_tokens = 0
    for step, obs in enumerate(t["observations"]):
        packet = obs["packet"]
        seen.update(key.delivered(packet))
        present = sorted(k for k, options in claims.items() if any(required <= seen for required in options))
        view_tokens += len(encoding.encode_ordinary(packet["view"]))
        issued = total_tokens(obs["usageToIssue"])
        decisions = t.get("decisions", [])
        next_usage = decisions[step]["usage"] if step < len(decisions) else {}
        entry = {
            "step": step,
            "covered": present,
            "sourceLines": len(seen),
            "elapsedMs": obs["elapsedMs"],
            "providerTokensToIssue": issued,
            "providerTokensThroughProcessing": issued + total_tokens(next_usage) if next_usage else None,
            "viewTokensDelivered": view_tokens,
        }
        if first is None and len(present) == len(claims):
            first = entry
        history.append(entry)
    assert history
    return {
        "id": t["id"],
        "repeat": t["repeat"],
        "arm": t["arm"],
        "history": history,
        "complete": first is not None,
        "firstComplete": first,
        "requiredClaims": len(claims),
        "finalClaimCoverage": len(history[-1]["covered"]),
        "sessionMs": t["totalElapsedMs"],
        "sessionTokens": total_tokens(t["totalUsage"]),
        "inputTokens": t["totalUsage"].get("input_tokens", 0),
        "outputTokens": t["totalUsage"].get("output_tokens", 0),
        "cachedInputTokens": t["totalUsage"].get("cached_input_tokens", 0),
        "viewTokens": view_tokens,
        "followups": len(history) - 1,
    }


def mid(values):
    return round(median(values), 3) if values else None


def difference(rows, metric):
    a = [metric(x) for x, _ in rows]
    b = [metric(y) for _, y in rows]
    delta = [y - x for x, y in zip(a, b, strict=True)]
    result = {
        "n": len(rows),
        "flatMedian": mid(a),
        "structureMedian": mid(b),
        "medianPairedDifference": mid(delta),
        "structureLower": sum(x < 0 for x in delta),
        "equal": delta.count(0),
        "structureHigher": sum(x > 0 for x in delta),
        "flatSum": sum(a),
        "structureSum": sum(b),
    }
    if delta:
        result["meanPairedDifference"] = round(mean(delta), 3)
    return result


def report(rows):
    arms = {}
    for arm in ARMS:
        sample = [r for r in rows if r["arm"] == arm]
        reached = [r["firstComplete"]["step"] for r in sample if r["complete"]]
        firsts = [r["firstComplete"] for r in sample if r["complete"]]
        arms[arm] = {
            "n": len(sample),
            "complete": sum(r["complete"] for r in sample),
            "openingComplete": sum(bool(r["firstComplete"] and r["firstComplete"]["step"] == 0) for r in sample),
            "claimsDelivered": sum(r["finalClaimCoverage"] for r in sample),
            "claimsRequired": sum(r["requiredClaims"] for r in sample),
            "completedBySourceResponse": [sum(s <= step for s in reached) for step in range(4)],
            "completeWithinSeconds": {str(s): sum(f["elapsedMs"] <= 1000 * s for f in firsts) for s in (5, 10, 20, 40)},
            "completeWithinProviderTokensToIssue": {
                str(n): sum(f["providerTokensToIssue"] <= n for f in firsts) for n in (15000, 30000, 45000)
            },
            "providerUsage": {
                k: sum(r[k] for r in sample) for k in ("inputTokens", "cachedInputTokens", "outputTokens")
            },
        }
    series = defaultdict(dict)
    for r in rows:
        pair = series[r["id"], r["repeat"]]
        assert r["arm"] not in pair
        pair[r["arm"]] = r
    pairs = [(p["flat"], p["structure"]) for p in series.values() if p.keys() == set(ARMS)]
    for a, b in pairs:
        assert a["history"][0]["covered"] == b["history"][0]["covered"]
    complete = [(a, b) for a, b in pairs if a["complete"] and b["complete"]]
    later = [(a, b) for a, b in complete if a["firstComplete"]["step"] > 0]
    comparisons = {}
    for label, cohort in (("bothComplete", complete), ("bothNeededFollowupAndCompleted", later)):
        comparisons[label] = {
            k: difference(cohort, lambda row, field=k: row["firstComplete"][field])
            for k in ("elapsedMs", "providerTokensToIssue", "viewTokensDelivered", "step")
        }
        processed = [
            (a, b)
            for a, b in cohort
            if all(r["firstComplete"]["providerTokensThroughProcessing"] is not None for r in (a, b))
        ]
        comparisons[label]["providerTokensThroughProcessing"] = difference(
            processed, lambda r: r["firstComplete"]["providerTokensThroughProcessing"]
        )
    comparisons["allPairedSessions"] = {
        k: difference(pairs, lambda row, field=k: row[field])
        for k in ("sessionMs", "sessionTokens", "followups", "viewTokens")
    }
    comparisons["openingViewTokens"] = difference(pairs, lambda r: r["history"][0]["viewTokensDelivered"])
    by_order = {}
    for arm in ARMS:
        subset = [(a, b) for a, b in later if next(iter(series[a["id"], a["repeat"]])) == arm]
        by_order[arm + "First"] = difference(subset, lambda r: r["firstComplete"]["elapsedMs"])
    outcome = Counter()
    for a, b in pairs:
        outcome[
            {
                (True, True): "both",
                (False, False): "neither",
                (True, False): "flatOnly",
                (False, True): "structureOnly",
            }[a["complete"], b["complete"]]
        ] += 1
    # Treat each question as the resampling unit. Its two repeats belong together.
    by_question = defaultdict(list)
    for a, b in pairs:
        by_question[a["id"]].append(int(b["complete"]) - int(a["complete"]))
    rng = random.Random(20261204)
    means = [mean(values) for values in by_question.values()]
    interval = None
    if means and len({len(v) for v in by_question.values()}) == 1:
        replicates = sorted(mean(rng.choices(means, k=len(means))) for _ in range(5000))
        interval = [round(replicates[i] * 100, 2) for i in (124, 4874)]
    return {
        "arms": arms,
        "pairs": len(pairs),
        "outcomes": dict(outcome),
        "pairedRecallDifference95PctQuestionBootstrapPoints": interval,
        "comparisons": comparisons,
        "nonOpeningTimeByFirstArm": by_order,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--record", type=Path)
    cli.add_argument("--long", action="store_true", help="Verify the independent long-document transfer panel")
    cli.add_argument("--write", action="store_true", help="Write the deterministic public score, otherwise verify it")
    args = cli.parse_args()
    folder = HERE / "long_fixture" if args.long else FIXTURE
    record = load(args.record or (LONG_RECORD if args.long else RECORD))
    encoding = tiktoken.get_encoding("cl100k_base")
    key = SourceKey(folder)
    rows = [score_trace(key, t, encoding) for t in record["trials"]]
    result = {
        "trialSHA256": digest(canonical(record)),
        "goldSHA256": digest((folder / "evaluation/gold.json").read_bytes()),
        "summary": report(rows),
        "rows": rows,
    }
    target = LONG_SCORES if args.long else SCORES
    if args.write:
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        assert load(target) == result
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
