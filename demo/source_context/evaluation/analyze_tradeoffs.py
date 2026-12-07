"""Compare matched answer support, provider usage and measured time on each evaluated question set."""

import argparse
import hashlib
import json
import random
import statistics as stats
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bundle_demo import COMPARISON, OUTPUT, Payload  # noqa: E402

PRESET = {
    "main": ("plain", "context"),
    "confirm": ("plain", "context"),
    "reserve": ("plain", "context"),
    "mixed": ("plain", "context"),
    "rates": ("plain", "context"),
    "census": ("plain", "grid_paths"),
    "cell-live": ("passages", "worksheet"),
    "office": ("plain", "row_context"),
    "collisions": ("plain", "family"),
    "office-live": ("plain", "compact"),
    "depth": ("search", "adaptive"),
    "guided": ("adaptive", "guided"),
    "full-library": ("passages", "library"),
    "indexed-live": ("library", "indexed"),
    "earlier-census": ("grid_paths", "dated_cells"),
    "period-answers": ("dated_cells", "precise_dates"),
    "edition-agents": ("passages", "tabular"),
    "editions": ("passages", "tabular"),
    "cell-receipts": ("ordinary", "cell_receipts"),
    "cell-citation-choice": ("ordinary", "cell_receipts"),
    "time-live": ("search", "computation"),
    "receipts": ("ordinary", "receipts"),
}


def interval(values):
    rng = random.Random(621036)
    replicates = sorted(stats.mean(rng.choices(values, k=len(values))) for _ in range(4000))
    return [round(100 * replicates[n], 2) for n in (99, 3899)]


def compare(rows, left, right):
    groups = {m: {(r["id"], r["repeat"]): r for r in rows if r["method"] == m} for m in (left, right)}
    assert groups[left].keys() == groups[right].keys()
    pairs = [(a, groups[right][k]) for k, a in sorted(groups[left].items())]
    questions = defaultdict(list)
    for a, b in pairs:
        questions[a["id"]].append(int(b["pass"]) - int(a["pass"]))
    deltas = [stats.mean(c) for c in questions.values()]
    both = [(a, b) for a, b in pairs if "input_tokens" in a["usage"] and "input_tokens" in b["usage"]]

    def totals(side):
        return {
            field: sum(p[side]["usage"].get(field, 0) for p in both)
            for field in ("input_tokens", "cached_input_tokens", "output_tokens")
        }

    ta, tb = totals(0), totals(1)
    for z in (ta, tb):
        z["uncachedInput"] = z["input_tokens"] - z["cached_input_tokens"]

    def per_supported(index, tokens):
        supported = sum(pair[index]["pass"] for pair in both)
        return {k: round(v / supported, 1) if supported else None for k, v in tokens.items()}

    def sumfield(field):
        return [sum(r[i][field] for r in pairs) for i in (0, 1)]

    return {
        "attemptsPerMethod": len(pairs),
        "distinctQuestions": len(questions),
        "fullySupported": sumfield("pass"),
        "allFactsCorrect": sumfield("factPass"),
        "pairedWins": sum(b["pass"] and not a["pass"] for a, b in pairs),
        "pairedLosses": sum(a["pass"] and not b["pass"] for a, b in pairs),
        "supportDeltaPP": round(100 * stats.mean(deltas), 2),
        "supportQuestionBootstrap95PP": interval(deltas),
        "pairsWithBothUsageReceipts": len(both),
        "providerTotalsOnBothReportedPairs": [ta, tb],
        "providerTokensPerSupportedAnswerOnBothReportedPairs": [per_supported(0, ta), per_supported(1, tb)],
        "tokenChangePercent": {k: round(100 * (tb[k] - v) / v, 2) if v else None for k, v in ta.items()},
        "medianPairedSecondsDelta": round(stats.median(b["seconds"] - a["seconds"] for a, b in pairs), 3),
        "medianSeconds": [round(stats.median(r[i]["seconds"] for r in pairs), 3) for i in (0, 1)],
        "meanCalls": [round(stats.mean(len(r[i]["actions"]) for r in pairs), 3) for i in (0, 1)],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    parser = Payload()
    parser.feed(OUTPUT.read_text())
    dataset = parser.data
    comparisons = {}
    for panel in dataset["panels"]:
        key = panel["key"]
        if key not in PRESET:
            continue
        left, right = PRESET[key]
        if right not in panel["methods"]:
            raise ValueError(f"{key}: requested method {right} absent from {panel['methods']}")
        comparisons[key] = {
            "recordSHA256": panel["sha"],
            "methods": [left, right],
            "byModel": {
                m: compare([r for r in panel["trials"] if r["model"] == m], left, right) for m in panel["models"]
            },
        }
    result = {
        "viewerSummarySHA256": hashlib.sha256(COMPARISON.read_bytes()).hexdigest(),
        "comparisons": comparisons,
        "notes": (
            "Support uses the same source rule and verdict as the viewer. Differences are paired by original "
            "question and repeat. Bootstrap draws resample questions. Usage comparisons include pairs with two "
            "returned receipts. Median time includes provider sessions under concurrent load. "
            "Dollar cost depends on pricing. The measures retain cached inputs and outputs."
        ),
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(len(comparisons), "paired comparisons")


if __name__ == "__main__":
    main()
