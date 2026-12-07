"""Repeat the exact paper queries with warm indexes and balanced per-reader order."""

import gzip
import hashlib
import json
import time
from statistics import median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.paper_tree.nodes import Source, sections, shuffled
from demo.library_transfer.paper_tree.pack import direct
from demo.library_transfer.paper_tree.storage import CachedRows
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from .native import ARMS
from .selection import OUT


def run(cold_counts):
    name = "latency-new-requests" if cold_counts else "latency"
    dest = OUT / "results" / f"{name}.json"
    if dest.exists():
        return study.read(dest)
    output = []
    cache = CachedRows()
    with DenseEncoder(CACHE) as encoder:
        for label in ("A", "B"):
            root = OUT / "inputs" / label
            for ordinal, q in enumerate(study.read(root / "selection.json")):
                uid = q["id"]
                raw = json.loads(gzip.decompress((OUT / "packets" / label / (uid + ".json.gz")).read_bytes()))
                f = root / "corpus" / raw["doc"]
                assert study.filehash(f) == raw["sourceSHA256"]
                src = Source(f.read_text().removesuffix("\n"))
                original, _ = sections(src)
                synthetic, _ = shuffled(original)
                groups = dict(
                    authorSection=original,
                    matchedSection=synthetic,
                    fixed500=src.windows(500, 50),
                    fixed5000=src.windows(5000, 500),
                    leafOnly=src.windows(190, 20),
                )
                indexes = {arm: Hybrid([src.text[n.lo : n.hi] for n in ns], cache) for arm, ns in groups.items()}
                for repeat in range(5):
                    offset = (ordinal + repeat) % len(ARMS)
                    order = ARMS[offset:] + ARMS[:offset]
                    start = time.perf_counter_ns()
                    v = encoder.encode([q["question"]], cache=False)[0]
                    embed = (time.perf_counter_ns() - start) / 1e6
                    for cap in (900, 5500) if repeat % 2 == 0 else (5500, 900):
                        for arm in order:
                            if cold_counts:
                                tokens.cache_clear()
                            start = time.perf_counter_ns()
                            leaf = np.argsort(-indexes["leafOnly"].scores(q["question"], v), kind="stable")
                            ranks = (
                                leaf
                                if arm == "leafOnly"
                                else np.argsort(-indexes[arm].scores(q["question"], v), kind="stable")
                            )
                            locators = [groups["leafOnly"][i] for i in leaf]
                            packet = direct(src, raw["doc"], cap, groups[arm], ranks, locators, False)
                            after = time.perf_counter_ns()
                            text = "\n\n".join(packet.parts)
                            assert hashlib.sha256(text.encode()).hexdigest() == raw["views"][f"{arm}/{cap}"]["sha256"]
                            output.append(
                                dict(
                                    id=uid,
                                    panel=label,
                                    arm=arm,
                                    cap=cap,
                                    repeat=repeat,
                                    queryEmbedMs=embed,
                                    rankRenderMs=(after - start) / 1e6,
                                )
                            )
                for idx in indexes.values():
                    idx.db.close()
    cache.db.close()
    assert len(output) == 72 * 5 * 5 * 2
    # Keep the first observed timings. Subsequent reports can be reproduced without re-timing native resources.
    study.write_once(dest, output)
    return output


def report(data, cold_counts):
    lines = []
    for cap in (900, 5500):
        for arm in ARMS:
            rs = [r for r in data if r["arm"] == arm and r["cap"] == cap]
            qs = sorted({r["id"] for r in rs})
            local = []
            full = []
            for uid in qs:
                obs = [r for r in rs if r["id"] == uid]
                local.append(median(r["rankRenderMs"] for r in obs))
                full.append(median(r["rankRenderMs"] + r["queryEmbedMs"] for r in obs))
            lines.append(
                [
                    cap,
                    arm,
                    len(qs),
                    round(median(local), 2),
                    round(median(full), 2),
                    round(float(np.percentile(full, 95)), 2),
                ]
            )
    md = [
        "# Repeated local search latency",
        "Seventy-two papers each receive the same original question on five complete repetitions per arm. "
        "Readers rotate through all five positions and both budget orders. The indexes are warm, each repetition "
        "uses a fresh CPU embedding, and each reader ranks and renders its own cited sources under the budget. "
        "All 3,600 results reproduce the bytes of their original frozen results. Each paper contributes its median "
        "of five repetitions before aggregation. End-to-end answering includes a separate model call.",
        (
            "This pass clears the reader’s display-token count cache before every arm of every simulated request. "
            "It measures full token accounting on a new request with the local search index open."
            if cold_counts
            else "This pass keeps the display-token count cache warm across identical repeated questions. "
            "It measures repeated reads of identical source sequences with the local search index open."
        ),
        table(
            [
                "Allowance",
                "Reader",
                "Papers",
                "Median ranking + rendering ms",
                "Median local query ms",
                "95th percentile local query ms",
            ],
            lines,
        ),
        "The local query times charge the same freshly measured embedding to every reader on that repetition. "
        "The timings describe a local CPU with shared competing work. They exclude initial index "
        "construction, Cosmos infrastructure and model generation.",
    ]
    name = "latency-new-requests" if cold_counts else "latency"
    (OUT / "results" / f"{name}.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    for clear_counts in (False, True):
        report(run(clear_counts), clear_counts)
