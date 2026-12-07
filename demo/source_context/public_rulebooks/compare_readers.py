"""Compare the frozen WCA treatments and the additional publisher-field development run."""

import argparse
import itertools
import statistics
import sys
from collections import Counter
from pathlib import Path

from evidence_audit import BASE, Evidence, rows_to_lines

sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from paired_analysis import compare  # noqa: E402
from quota_cli import digest, load, save  # noqa: E402
from run_pilot import citations, slug  # noqa: E402
from score_pilot import TOKENIZER  # noqa: E402

ARMS = ("plain", "context", "governing_context", "publisher_context")


def trace(record, work, evidence):
    job = record["id"], "passages", record["repeat"]
    raw = load(work / record["model"] / record["arm"] / "answers" / (slug(job) + ".json"))
    ordinary = set()
    extra = set()
    base_tokens = extra_tokens = repeated = 0
    sizes = []
    for log, action in zip(raw["observations"], record["actions"], strict=True):
        assert log["arguments"] == action["arguments"]
        sources = log["result"].get("sources", [])
        n = action["baseCount"]
        ordinary |= rows_to_lines(sources[:n])
        extra |= rows_to_lines(sources[n:])
        base_tokens += sum(len(TOKENIZER.encode(s["text"], disallowed_special=())) for s in sources[:n])
        extra_tokens += sum(len(TOKENIZER.encode(s["text"], disallowed_special=())) for s in sources[n:])
        sizes.append(action["resultTokens"])
        repeated += sum(sizes)
    seen = ordinary | extra
    cited = {
        (doc, n)
        for doc, lo, hi in citations(raw["answer"])
        if lo <= hi and hi - lo < len(seen)
        for n in range(lo, hi + 1)
    }
    visible = evidence.conditions(evidence.keys[record["id"]], seen)
    final = {
        "allListedRangesReturned": sum(x["allListedRanges"] for x in visible.values()),
        "allCorrectEditionRuleRangesReturned": sum(x["allListedRuleRangesInNamedEdition"] for x in visible.values()),
        "claimsWithRequiredEditionStampsReturned": sum(x["allRequiredEditionStamps"] is True for x in visible.values()),
        "supplementalOnlyEditionStamps": sum(n == 3 for _, n in extra - ordinary),
        "supplementalOnlyEditionStampsInAnswerCitations": sum(n == 3 for _, n in (extra - ordinary) & cited),
        "passageTextTokens": base_tokens,
        "supplementalTextTokens": extra_tokens,
        "repeatedSerializedToolTokens": repeated,
    }
    return {
        "id": record["id"],
        "repeat": record["repeat"],
        "category": record["category"],
        "strictPass": record["pass"],
        "materialExtra": record["materialExtra"],
        "anyInvalidCitation": bool(record["invalidCitations"]),
        "allFactsCorrect": all(c["correct"] for c in record["claims"]),
        "allFactsCorrectAndSupported": all(c["correct"] and c["supported"] for c in record["claims"]),
        "numberOfClaims": len(record["claims"]),
        "claimsCorrect": sum(c["correct"] for c in record["claims"]),
        "claimsCorrectAndSupported": sum(c["correct"] and c["supported"] for c in record["claims"]),
        "inputTokens": record["usage"]["input_tokens"],
        "cachedTokens": record["usage"].get("cached_input_tokens", 0),
        "outputTokens": record["usage"]["output_tokens"],
        "searchCalls": len(raw["observations"]),
        "answerSeconds": record["modelSeconds"],
        "wallSeconds": record["wallSeconds"],
        "mcpSeconds": record["mcpSeconds"],
        **final,
    }


def totals(rows):
    skip = {"id", "repeat", "category", "answerSeconds", "mcpSeconds", "wallSeconds"}
    c = Counter()
    for r in rows:
        c.update({k: v for k, v in r.items() if k not in skip})
    return {
        "trials": len(rows),
        **dict(c),
        "meanAnswerInputTokens": round(c["inputTokens"] / len(rows), 2),
        "meanSupplementalSourceTokens": round(c["supplementalTextTokens"] / len(rows), 2),
        "medianModelSeconds": round(statistics.median(r["answerSeconds"] for r in rows), 3),
        "medianWallSeconds": round(statistics.median(r["wallSeconds"] for r in rows), 3),
        "medianMCPSeconds": round(statistics.median(r["mcpSeconds"] for r in rows), 5),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("study", "primary", "development", "primary-work", "development-work", "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    a = p.parse_args()
    old, new = load(a.primary), load(a.development)
    for k in ("manifest", "answerModels", "judgeModel", "reasoning", "repeats", "followupBudget"):
        assert old["freeze"][k] == new["freeze"][k]
    for src, hash_ in old["freeze"]["implementation"].items():
        if src in new["freeze"]["implementation"]:
            assert new["freeze"]["implementation"][src] == hash_
    assert set(old["freeze"]["arms"]) == set(ARMS[:3]) and new["freeze"]["arms"] == list(ARMS[-1:])
    evidence = Evidence(a.study)
    models = {}
    all_rows = old["trials"] + new["trials"]
    for q in evidence.keys:
        assert len({r["actions"][0]["baseSHA256"] for r in all_rows if r["id"] == q}) == 1
    for model in old["freeze"]["answerModels"]:
        selected = [r for r in all_rows if r["model"] == model]
        by_arm = {}
        per_category = {}
        safe = {}
        for arm in ARMS:
            rows = [
                trace(r, a.development_work if arm == "publisher_context" else a.primary_work, evidence)
                for r in selected
                if r["arm"] == arm
            ]
            assert len(rows) == 2 * len(evidence.keys)
            safe[arm] = rows
            by_arm[arm] = totals(rows)
            per_category[arm] = {
                category: totals(list(group))
                for category, group in itertools.groupby(
                    sorted(rows, key=lambda r: r["category"]), key=lambda r: r["category"]
                )
            }
        qs = {}
        for q in evidence.keys:
            qs[q] = {
                arm: {
                    k: sum(r[k] for r in rows if r["id"] == q)
                    for k in (
                        "strictPass",
                        "allFactsCorrect",
                        "allFactsCorrectAndSupported",
                        "anyInvalidCitation",
                        "claimsWithRequiredEditionStampsReturned",
                        "supplementalOnlyEditionStampsInAnswerCitations",
                    )
                }
                for arm, rows in safe.items()
            }
        models[model] = {
            "byArm": by_arm,
            "byCategory": per_category,
            "pairedQuestionResults": qs,
            "pairedDevelopmentComparisons": [compare(selected, arm, "publisher_context", 5000) for arm in ARMS[:3]],
        }
    save(
        a.output,
        {
            "method": "Development treatment was designed after reading the real publisher markup and the "
            "initial non-activation result, before primary answer grading completed. The 21 questions, original bytes, "
            "model tiers, blind grading and exact ranked prefixes were retained. Descriptive resampling keeps each "
            "question's two repeats together. Separate wall times come from overlapping model panels on a shared host. "
            "Citations and exact ranges describe evidence delivery. Equivalent sources may also support an answer.",
            "primaryScorecardSHA256": digest(a.primary.read_bytes()),
            "developmentScorecardSHA256": digest(a.development.read_bytes()),
            "publisherFreeze": new["freeze"],
            "developmentReceiptVerification": new["providerReceiptVerification"],
            "developmentCoordinateReplay": new["localPublicReplay"],
            "verifiedOpeningPrefixesAllIdentical": True,
            "byModel": models,
            "azureRequests": 0,
        },
    )


if __name__ == "__main__":
    main()
