"""Measure per-claim original-source exposure, paired wins/losses, token cost and in-process latency."""

import argparse
import hashlib
import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens

from .reader import ARMS, aspect_packet

CONDITIONS = (*ARMS, *(f"aspect-{arm}" for arm in ARMS))


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    gold_path = args.fixture / "gold.json"
    questions = json.loads(gold_path.read_text())
    random.Random(20261206).shuffle(questions)
    rows, index_stats = [], {}
    with DenseEncoder(cache_path=args.cache) as encoder:
        engine = Engine(args.fixture / "corpus", encoder)
        try:
            index_stats = engine.stats
            engine.packet("Warm the local reader", "flat")
            with (args.output / "packets.jsonl").open("w") as receipts:
                for idx, q in enumerate(questions):
                    for budget in args.budgets:
                        arms = list(CONDITIONS)
                        random.Random(f"aspects/{idx}/{budget}").shuffle(arms)
                        for arm in arms:
                            if arm.startswith("aspect-"):
                                packet = aspect_packet(engine, q["question"], arm[7:], budget)
                            else:
                                packet = engine.packet(q["question"], arm, budget)
                                packet.update(
                                    queryCount=1,
                                    searchInputTokens=tokens(q["question"]),
                                    clientCalls=1,
                                    aspectQueries=[],
                                )
                            visible = [
                                packet_result({"facts": [fact]}, packet, engine.lines).get("wholeWitnessesExposed")
                                for fact in q["facts"]
                            ]
                            row = dict(
                                question=q["id"],
                                genre=q.get("genre", "unspecified"),
                                budget=budget,
                                arm=arm,
                                full=all(visible),
                                facts=visible,
                                tokens=packet["tokens"],
                                retrievalMs=packet["retrievalMs"],
                                queryCount=packet["queryCount"],
                                searchInputTokens=packet["searchInputTokens"],
                                split=bool(packet["aspectQueries"]),
                            )
                            rows.append(row)
                            receipts.write(json.dumps({**row, "packet": packet}, ensure_ascii=False) + "\n")
        finally:
            engine.close()
    groups = defaultdict(dict)
    for row in rows:
        groups[(row["budget"], row["arm"])][row["question"]] = row
    summary = {}
    comparisons = {}
    for (budget, arm), item in groups.items():
        results = list(item.values())
        times = sorted(r["retrievalMs"] for r in results)
        key = f"{budget}/{arm}"
        summary[key] = dict(
            questions=len(item),
            full=sum(r["full"] for r in results),
            factsExposed=sum(sum(r["facts"]) for r in results),
            factsTotal=sum(len(r["facts"]) for r in results),
            split=sum(r["split"] for r in results),
            evidenceTokensMean=statistics.mean(r["tokens"] for r in results),
            msMedian=statistics.median(times),
            msP95=times[max(0, (95 * len(times) + 99) // 100 - 1)],
            searchInputTokensMean=statistics.mean(r["searchInputTokens"] for r in results),
            meanQueries=statistics.mean(r["queryCount"] for r in results),
        )
        if arm == "aspect-structure":
            for base in [a for a in CONDITIONS if a != arm]:
                control = groups[(budget, base)]
                wins = [q for q, r in item.items() if r["full"] and not control[q]["full"]]
                losses = [q for q, r in item.items() if not r["full"] and control[q]["full"]]
                by_genre = defaultdict(Counter)
                for q, r in item.items():
                    counter = by_genre[r["genre"]]
                    counter["n"] += 1
                    counter["wins"] += int(q in wins)
                    counter["losses"] += int(q in losses)
                comparisons[f"{key} vs {base}"] = dict(wins=wins, losses=losses, byGenre=by_genre)
    write(
        args.output / "summary.json",
        dict(
            fixture=str(args.fixture),
            goldSHA256=digest(gold_path),
            implementationSHA256=digest(Path(__file__).with_name("reader.py")),
            stats=index_stats,
            summary=summary,
            comparisons=comparisons,
        ),
    )
    print(json.dumps(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--budgets", type=int, nargs="+", default=[450, 900])
    run(parser.parse_args())


if __name__ == "__main__":
    main()
