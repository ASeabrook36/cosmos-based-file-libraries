"""Count unique answer and review sessions from the experiment receipts, keeping provider accounting separate."""

import argparse
import gzip
import json
from collections import Counter

import trial


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    root = trial.OUT
    ids = set()
    usage = Counter()
    counts = Counter()
    cohorts = {}

    def record(receipts, category):
        for rec in receipts:
            assert rec["model"] in set(trial.MODELS.values())
            assert rec["thread"] and rec["thread"] not in ids
            ids.add(rec["thread"])
            usage.update(rec["usage"])
            counts[category + "Sessions"] += 1
            counts["physicalAttempts"] += len(rec["attempts"])

    for slug in (".", "recovery", "autolink", "line-transfer", "native", "native/sparse", "native/groups"):
        base = root / slug
        n = 0
        before = len(ids)
        for tier in trial.MODELS:
            if slug.startswith("native"):
                answers = trial.read(base / tier / "answers.json")
                record([r["receipt"] for r in answers], "answer")
            else:
                answers = json.loads(gzip.decompress((base / tier / "traces.json.gz").read_bytes()))
                for r in answers:
                    record(r["turns"], "answer")
            n += len(answers)
        cohorts[slug] = dict(answers=n, sessions=len(ids) - before)
        counts["answerTrajectories"] += n
    for base in sorted(root.rglob("reviews.json")):
        rs = trial.read(base)["reviews"]
        record([r["receipt"] for r in rs], "review")
    result = dict(
        completedUniqueSessions=len(ids),
        counts=dict(counts),
        usage=dict(usage),
        answerCohorts=cohorts,
        reusedPriorOrdinaryAnswers=32,
    )
    dest = root / "session-inventory.json"
    if args.verify:
        assert result == trial.read(dest)
    else:
        trial.save(dest, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
