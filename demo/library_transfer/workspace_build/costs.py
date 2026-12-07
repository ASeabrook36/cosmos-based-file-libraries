"""Measure the signed packet produced by each source policy in shuffled, independent warm-index trials."""

import argparse
import gzip
import json
import random
import statistics
import time
from contextlib import ExitStack
from unittest.mock import patch

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import terms, tokens

from . import reader
from .fast_packet import FastPacket
from .freeze import verify
from .index import CACHE, OUT
from .reader import SEEDS, Library

CAP = 1900
MODES = [(n, w) for w in (190, 425) for n in ("flat", "near", "whole")] + [("same", 425), ("directory", 425)]


def replay(panel, fast=False):
    verify()
    dest = OUT / panel
    target = dest / ("warm-costs-fast.json" if fast else "warm-costs.json")
    packetfile = dest / "packets.jsonl.gz"
    if target.exists():
        assert study.read(target)["packets"] == study.filehash(packetfile)
        return
    with gzip.open(packetfile, "rt") as f:
        signed = {r["id"]: r["arms"] for r in map(json.loads, f)}
    qs = study.read(dest / "queries.json")
    nums = random.Random(164799)
    # A question at most once per round; its selected text per arm must match the original frozen return.
    with ExitStack() as stack:
        if fast:
            stack.enter_context(patch.object(reader, "Packet", FastPacket))
        directory = CACHE / "local-index-v1" / panel
        lib = Library(directory, stack)
        enc = stack.enter_context(DenseEncoder())
        enc.encode(["local benchmark warm-up"], cache=False)
        times, sizes = {}, {}
        for _ in range(3):
            order = list(qs)
            nums.shuffle(order)
            for q in order:
                question = q["question"]
                key = q["id"]
                start = time.perf_counter()
                vector = enc.encode([question], cache=False)[0]
                encode_ms = (time.perf_counter() - start) * 1000
                methods = MODES.copy()
                nums.shuffle(methods)
                for mode, width in methods:
                    tokens.cache_clear()
                    start = time.perf_counter()
                    scores = lib.flat[width].scores(question, vector)
                    ranks = np.argsort(-scores, kind="stable")[:SEEDS].tolist()
                    words = terms(question)
                    fields = lib.field_order(words) if mode == "directory" else []
                    packet = lib.packet(width, mode, ranks, scores, fields, set(words), CAP)
                    ms = (time.perf_counter() - start) * 1000 + encode_ms
                    name = f"{mode}{width}"
                    assert signed[key][f"{CAP}/{name}"]["visibleSHA256"] == packet["visibleSHA256"]
                    times.setdefault(name, {}).setdefault(key, []).append(round(ms, 4))
                    sizes.setdefault(name, {})[key] = packet["tokens"]
    result = {}
    for name, rows in times.items():
        medians = [statistics.median(z) for z in rows.values()]
        result[name] = dict(
            questions=len(rows),
            meanTokens=round(statistics.mean(sizes[name].values()), 1),
            medianMs=round(float(np.median(medians)), 2),
            p95Ms=round(float(np.quantile(medians, 0.95)), 2),
        )
    sizes_bytes = {p.name: p.stat().st_size for p in directory.iterdir() if p.is_file()}
    study.write_once(
        target,
        dict(
            corpus=panel,
            packets=study.filehash(packetfile),
            conditions=(
                "Warm in-memory model and OS cache. Question encoded without cache. Three shuffled repeats "
                "with isolated token caches. Shared machine. Source return only."
            ),
            cap=CAP,
            summary=result,
            ms=times,
            bytes=sizes_bytes,
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel")
    cli.add_argument("--fast", action="store_true")
    args = cli.parse_args()
    replay(args.panel, args.fast)
