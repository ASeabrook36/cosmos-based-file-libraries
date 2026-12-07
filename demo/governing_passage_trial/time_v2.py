"""Time reconstructing the exact nearby card against the released, budget-matched governing implementation."""

import argparse
import json
import random
import time
from contextlib import closing
from statistics import median

from run_v2 import FIXTURE, OUT

from demo.governing_passage_trial import reader_v2 as reader
from demo.governing_passage_trial.run_models import qc

REPEATS = 16


def nearby(lib, question, budget):
    hits = lib.hits(question)
    base = [lib.row(key) for hit in hits for key in hit.keys()]
    seen = {(r["document"], r["start_line"]) for r in base}
    options = reader.packed_options([], lib.nearby(hits, seen))
    return reader.packet(base + options[budget])


def measure(verify):
    packets = qc.load(OUT / "packets.json")
    summary = {}
    rng = random.Random(20261206)
    order = [(i, p) for p in packets for i in range(REPEATS)]
    rng.shuffle(order)
    with closing(reader.GoverningLibrary(FIXTURE / "corpus")) as lib:
        for repeat, p in order:
            qid = p["id"]
            # A replay must spend the exact extra evidence budget assigned to this question at the freeze.
            additional = p["nearby"]["sources"][len(p["base"]) :]
            budget = reader.packet(additional)["tokens"]
            group = summary.setdefault(
                qid, {"extraTokenBudget": budget, "nearbyMs": [], "governingMs": [], "deltaMs": []}
            )
            observations = {}
            for arm in ("governing", "nearby") if repeat % 2 else ("nearby", "governing"):
                start = time.perf_counter_ns()
                card = (
                    lib.pair(p["question"])["governing"] if arm == "governing" else nearby(lib, p["question"], budget)
                )
                elapsed = (time.perf_counter_ns() - start) / 1e6
                assert card == {k: v for k, v in p[arm].items() if k != "promptTokens"}
                observations[arm] = elapsed
                group[arm + "Ms"].append(elapsed)
            group["deltaMs"].append(observations["governing"] - observations["nearby"])
    measures = {k: median(median(g[k]) for g in summary.values()) for k in ("nearbyMs", "governingMs", "deltaMs")}
    target = OUT / "warm-reader-timing.json"
    info = {
        "mode": "Warm local index; compare the exact nearby card at its preassigned extra token budget to "
        "the released governing code, which builds both cards to ensure equal budgets. Wall time includes "
        "search and exact-card generation, excluding model, initial ingestion, JSON disk output and networking.",
        "repeats": REPEATS,
        "questions": len(packets),
        "sourceDigest": qc.digest((OUT / "packets.json").read_bytes()),
    }
    if verify:
        stored = qc.load(target)
        assert info == {k: stored[k] for k in info}
        assert {k: v["extraTokenBudget"] for k, v in summary.items()} == {
            k: v["extraTokenBudget"] for k, v in stored["perQuestion"].items()
        }
    else:
        qc.save(target, {**info, "medianOfQuestionMedians": measures, "perQuestion": summary})
    print(json.dumps(measures))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    measure(p.parse_args().verify)
