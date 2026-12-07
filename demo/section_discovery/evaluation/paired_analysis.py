"""Descriptive paired comparisons, keeping a question's two repeats together."""

import argparse
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path


def compare(rows, left, right, samples):
    grouped = defaultdict(dict)
    for row in rows:
        grouped[row["id"]][row["arm"], row["repeat"]] = row
    pairs = [
        ([block[left, i] for i in (1, 2)], [block[right, i] for i in (1, 2)]) for _, block in sorted(grouped.items())
    ]

    def difference(blocks):
        a = [r for left_rows, _ in blocks for r in left_rows]
        b = [r for _, right_rows in blocks for r in right_rows]
        return {
            "passRateDifferencePoints": 100 * (sum(r["pass"] for r in b) - sum(r["pass"] for r in a)) / len(a),
            "medianSecondsDifference": statistics.median(r["wallSeconds"] for r in b)
            - statistics.median(r["wallSeconds"] for r in a),
            "inputTokenChangePercent": 100
            * (sum(r["usage"]["input_tokens"] for r in b) / sum(r["usage"]["input_tokens"] for r in a) - 1),
        }

    rng = random.Random(20261203)
    point = difference(pairs)
    boot = [difference(rng.choices(pairs, k=len(pairs))) for _ in range(samples)]
    intervals = {}
    for metric, value in point.items():
        q = statistics.quantiles([trial[metric] for trial in boot], n=40, method="inclusive")
        intervals[metric] = {"observed": round(value, 2), "resamplingRange95": [round(q[0], 2), round(q[-1], 2)]}
    return {
        "reference": left,
        "comparison": right,
        "uniqueQuestions": len(pairs),
        "comparisonHadLowerMeanLatencyOnQuestions": sum(
            sum(r["wallSeconds"] for r in b) < sum(r["wallSeconds"] for r in a) for a, b in pairs
        ),
        "effects": intervals,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scorecard", type=Path)
    p.add_argument("reference")
    p.add_argument("comparisons", nargs="+")
    args = p.parse_args()
    rows = json.loads(args.scorecard.read_bytes())["trials"]
    out = {
        "method": "5,000 paired question-level resamples with replacement within this fixed, purpose-selected domain. "
        "Both repeats stay together. The intervals describe sensitivity to question mix. "
        "A perfect score cannot establish population-level equivalence.",
        "pairs": [compare(rows, args.reference, other, 5000) for other in args.comparisons],
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
