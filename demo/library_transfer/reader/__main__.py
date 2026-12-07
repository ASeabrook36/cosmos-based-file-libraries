"""Build a frozen local index and retrieve source-only evidence for neutral questions."""

import argparse
import json
from pathlib import Path

from . import BUDGET, DenseEncoder, Engine


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--questions", type=Path)
    group.add_argument("--query")
    cli.add_argument("--arm", choices=("flat", "nearby", "structure", "aliases"), default="structure")
    cli.add_argument("--aliases", type=Path, help="Optional source-addressed, search-only index records")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--stats", type=Path)
    cli.add_argument("--cache", type=Path, help="Optional SQLite embedding cache for replay")
    cli.add_argument("--budget", type=int, default=BUDGET)
    args = cli.parse_args()
    extra = json.loads(args.aliases.read_text()) if args.aliases else []
    with DenseEncoder(cache_path=args.cache) as encoder:
        engine = Engine(args.corpus, encoder, extra_records=extra)
        try:
            stats = {
                **engine.stats,
                "inferredEmbeddingsAtBuild": encoder.inferred,
                "cachedEmbeddingsAtBuild": encoder.warm_hits,
                "inferenceBuildSeconds": encoder.elapsed,
            }
            if args.query:
                result = engine.packet(args.query, args.arm, args.budget)
            else:
                qs = json.loads(args.questions.read_text())
                result = []
                for i, q in enumerate(qs):
                    if set(q) - {"id", "question"}:
                        raise ValueError("Supply neutral id/question pairs only")
                    arms = ["flat", "nearby", "structure"] + (["aliases"] if extra else [])
                    # Counterbalance timing order. Each query embedding is computed anew for every condition.
                    arms = arms[i % len(arms) :] + arms[: i % len(arms)]
                    result.append({**q, "arms": {a: engine.packet(q["question"], a, args.budget) for a in arms}})
            if args.stats:
                args.stats.write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n")
            value = json.dumps(result, indent=2, ensure_ascii=False)
            if args.output:
                args.output.write_text(value + "\n")
            else:
                print(value)
        finally:
            engine.close()


if __name__ == "__main__":
    main()
