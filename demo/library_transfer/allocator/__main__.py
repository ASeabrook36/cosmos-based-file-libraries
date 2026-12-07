"""Generate blinded packets with a fixed source-unit count and optional per-question token-matched controls."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder, Engine

from .engine import CompactReader


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--questions", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--budget", type=int, default=900)
    cli.add_argument("--matched-controls", action="store_true")
    args = cli.parse_args()
    questions = json.loads(args.questions.read_text())
    if any(set(q) != {"id", "question"} for q in questions):
        raise ValueError("Supply neutral id/question pairs only")
    with DenseEncoder(args.cache) as encoder:
        engine = Engine(args.corpus, encoder)
        try:
            reader = CompactReader(engine)
            rows = []
            for q in questions:
                candidate = reader.packet(q["question"], args.budget)
                arms = {"compact": candidate}
                if args.matched_controls:
                    # Tiny files may produce less than the underlying reader's minimum API budget.
                    budget = max(candidate["tokens"], 48)
                    for arm in ("flat", "nearby", "structure"):
                        arms[arm + "_matched"] = engine.packet(q["question"], arm, budget)
                rows.append({**q, "arms": arms})
            args.output.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
        finally:
            engine.close()


if __name__ == "__main__":
    main()
