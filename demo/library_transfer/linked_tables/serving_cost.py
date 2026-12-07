"""Measure real per-strategy search latency and verify each ordinary, row and linked opening."""

import argparse
import random
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

from . import outcomes, prepare
from .reader import Library
from .serving import Search

METHODS = ("flat", "nearby", "independent", "relocated", "linked", "guarded")


def run(panel):
    src = prepare.OUT / panel
    selected = study.read(prepare.OUT / "selection.json")["groups"][panel]
    goldfree = {
        r["id"]: outcomes.load(src / (prepare.sha(r["id"])[:20] + ".json.gz"))["ranges"]["library"] for r in selected
    }
    started = perf_counter()
    lib = Library(selected)
    parse_seconds = perf_counter() - started
    timings = defaultdict(list)
    cases = {}
    with tempfile.TemporaryDirectory(prefix="library-linked-cold-") as tmp:
        with DenseEncoder(Path(tmp) / "vectors.sqlite") as encoder:
            ix = Search(lib, encoder)
            encoded_at_ingestion = encoder.inferred
            try:
                # First pass verifies the same evidence actually reaches the standalone reader and warms token counts.
                for item in selected:
                    key, q = item["id"], item["question"]
                    vector = encoder.encode([q], cache=False)[0]
                    for method in METHODS:
                        for cap in (900, 1900):
                            packet, detail = ix.retrieve(q, method, cap, vector=vector)
                            if method != "guarded":
                                assert packet == goldfree[key][f"{method}/{cap}"]
                            else:
                                if detail["route"] == "flat":
                                    assert packet == goldfree[key][f"flat/{cap}"]
                                if cap == 900:
                                    cases[key] = dict(route=detail["route"], reason=detail["reason"], packet=packet)
                work = [(r, method) for r in selected for method in METHODS]
                for rep in range(3):
                    random.Random(19151 + rep).shuffle(work)
                    for item, method in work:
                        packet, time = ix.retrieve(item["question"], method, 900)
                        expected = (
                            cases[item["id"]]["packet"]
                            if method == "guarded"
                            else goldfree[item["id"]][method + "/900"]
                        )
                        assert packet == expected
                        timings[method].append(dict(id=item["id"], rep=rep, **time))
                cold = dict(
                    sharedProjectionSeconds=parse_seconds,
                    indices=ix.build,
                    linksArrayBytes=ix.links["linked"].nbytes,
                    storedEdges=len(ix.links["linked"]),
                    sourceTextBytes=sum(len(v.text.encode()) for v in lib.sources.values()),
                    uniqueEncodedStrings=encoded_at_ingestion,
                    note="Cold independent flat index, then incremental structural index sharing the same "
                    "new, content-addressed vector cache. The guarded reader requires both indexes.",
                )
            finally:
                ix.close()
    summaries = {}
    for method, vs in timings.items():
        summaries[method] = dict(
            samples=len(vs),
            times={
                key: dict(
                    mean=mean(z[key] for z in vs),
                    median=median(z[key] for z in vs),
                    p95=float(np.quantile([z[key] for z in vs], 0.95)),
                )
                for key in ("totalMs", "encodeMs", "rankMs", "packMs")
            },
        )
    out = src / "serving-cost.json"
    body = dict(
        cold=cold,
        guarded=cases,
        verifiedFrozenPackets=len(selected) * 5 * 2,
        timing="Each timed operation encodes its question anew, ranks one requested strategy and packs "
        "a 900-token response. Randomized interleaving on the shared host. No model or network calls.",
        measures=summaries,
        samples=timings,
    )
    if not out.exists():
        study.qc.save(out, body)
    else:
        prior = study.read(out)
        assert prior["verifiedFrozenPackets"] == body["verifiedFrozenPackets"] and prior["guarded"] == cases
    print(panel, {k: round(v["times"]["totalMs"]["median"], 2) for k, v in summaries.items()}, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
