"""Counterbalance the warm cost of returning the exact same ranked originals with and without display rendering."""

import argparse
import random
from collections import defaultdict
from statistics import median, quantiles
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.eval.index_footprint import footprint
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine

from .reader import batch_open
from .serving import RankedRangeReader


def measure(panel):
    independent = panel in ("u1", "u2")
    out = study.root_for(("menu-transfer-" if independent else "menu-") + panel)
    parent = study.root_for(panel + "-base" if independent else panel)
    source = study.ROOT / study.read(parent / "design.json")["fixture"] / "corpus"
    if independent:
        cat = study.root_for(panel + "-catalogue-ingest")
        expected = study.read(out / "reader-packets.json")
    else:
        digest = study.read(out / "menu-provenance.json")["catalogueSHA256"]
        cat = next(p.parent for p in study.RECORDS.glob("*ingest/records.json") if study.filehash(p) == digest)
        expected = study.read(out / "rank-control-packets.json")
    ids = {p["id"]: p for p in expected}
    costs = defaultdict(list)
    shapes = {}
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as enc:
        e = Engine(source, enc)
        fast = RankedRangeReader(e, study.read(cat / "records.json"))
        raw = RawReader(e)
        try:
            shapes = {
                n: footprint(ix)[0]
                for n, ix in (
                    ("raw190", e.flat_index),
                    ("raw125", raw.fine_index),
                    ("raw425", raw.wide_index),
                    ("ranges", fast.index),
                )
            }
            overlap_bytes = sum(v.nbytes for v in fast.overlaps)
            for q in expected:
                query = q["question"]
                menu = fast.menu(query)
                opt = [o["id"] for o in menu["options"]]
                for cap in (48, 120, 400, 900, 1400):
                    a = fast.packet(query, source, cap)
                    b = batch_open(menu, opt, source, cap)
                    assert all(a[k] == b[k] for k in ("text", "tokens", "sources", "selected", "sumPrices"))
                    if cap == 900:
                        assert all(a[k] == q["arms"]["ranked_with_notes"][k] for k in ("text", "tokens", "sources"))
            arms = ("flat", "raw425", "raw_multiscale", "ranked_single", "ranked_with_menu")
            rng = random.Random(study.STUDY_SEED)
            for rep in range(3):
                order = sorted(ids)
                rng.shuffle(order)
                for i, q in enumerate(order):
                    query = ids[q]["question"]
                    offset = (i + rep) % len(arms)
                    names = arms[offset:] + arms[:offset]
                    for name in names[::-1] if rep % 2 else names:
                        start = perf_counter()
                        if name == "ranked_single":
                            view = fast.packet(query, source, 900)
                        elif name == "ranked_with_menu":
                            m = fast.menu(query)
                            view = batch_open(m, [opt["id"] for opt in m["options"]], source)
                        elif name == "flat":
                            view = e.packet(query, "flat", 900)
                        else:
                            view = raw.packet(query, name, 900)
                        ms = (perf_counter() - start) * 1000
                        costs[name].append({"id": q, "ms": ms, "tokens": view["tokens"]})
        finally:
            raw.close()
            fast.close()
            e.close()
    standalone = {}
    for name, indices in (
        ("flat", ("raw190",)),
        ("raw425", ("raw425",)),
        ("raw_multiscale", ("raw125", "raw425")),
        ("ranked_single", ("raw190", "ranges")),
    ):
        standalone[name] = {k: sum(shapes[ix][k] for ix in indices) for k in shapes["raw190"]}
    summary = {
        a: {
            "count": len(rs),
            "p50": round(median(r["ms"] for r in rs), 2),
            "p95": round(quantiles([r["ms"] for r in rs], n=100, method="inclusive")[94], 2),
        }
        for a, rs in costs.items()
    }
    d = {
        "panel": panel,
        "summary": summary,
        "samples": costs,
        "sourceParityComparisons": 5 * len(ids),
        "standalone": standalone,
        "extraPrecomputedOverlapIntegerBytes": overlap_bytes,
        "indexedNotesFileBytes": (cat / "records.json").stat().st_size,
        "notes": "Three serial warm searches per question and reader, rotating and reversing lookup order on a shared "
        "machine. Each calls the local encoder. Original and optimized ranked search re-open, hash and verify "
        "source files; conventional readers return their immutable snapshot. Exact source, selection and "
        "token parity verified at five budgets. Storage counts actual committed local FTS5 pages and float32 "
        "vectors for only the required indexes. Small Python container/reader metadata are excluded. "
        "The range reader's overlap integers and the original ingest catalogue are reported separately.",
    }
    study.write_once(out / "single-return-cost.json", d)
    print(panel, summary, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panels", nargs="+", choices=("primary", "unscoped", "u1", "u2"))
    for panel in p.parse_args().panels:
        measure(panel)
