"""Time the isolated 500-index presentation step for the three 900-token serving strategies."""

import gzip
import hashlib
import json
import time
from statistics import median

import numpy as np

from demo.library_transfer.eval import study

from .crop import Crops
from .crossover import ROOT
from .engine import pack
from .physical import load, paths
from .sizes import REGISTRY


def run():
    modes = ["v500Nearby", "leading425Serve", "centered425Serve"]
    timings = []
    for tag in REGISTRY:
        path = ROOT / tag
        order = json.loads(gzip.decompress((path / "orders.json.gz").read_bytes()))["500"]
        expected = {
            (r["id"], r["arm"]): r["packetSHA256"]
            for r in json.loads(gzip.decompress((path / "receipts.json.gz").read_bytes()))
            if r["cap"] == 900 and r["arm"] in modes
        }
        location, _, _ = paths(tag, 500)
        sets = {key: load(location / key) for key in {r["scope"] for r in order.values()}}
        for rep in range(3):
            for n, (qid, q) in enumerate(order.items()):
                src = sets[q["scope"]].chunks
                shift = (rep + n) % len(modes)
                for mode in modes[shift:] + modes[:shift]:
                    start = time.perf_counter_ns()
                    choices = (
                        src
                        if mode == "v500Nearby"
                        else Crops(src, q["query"], "leading" if mode == "leading425Serve" else "centered")
                    )
                    v = pack(choices, q["neighbor"], 900)
                    elapsed = (time.perf_counter_ns() - start) / 1_000_000
                    assert (
                        hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                        == expected[qid, mode]
                    )
                    timings.append(dict(panel=tag, id=qid, passIndex=rep, mode=mode, ms=elapsed))
        for idx in sets.values():
            idx.hybrid.db.close()
    summary = []
    for tag in ["all", *REGISTRY]:
        for mode in modes:
            subset = [
                r["ms"]
                for r in timings
                if r["passIndex"] > 0 and (r["panel"] == tag or tag == "all") and r["mode"] == mode
            ]
            summary.append(
                dict(
                    panel=tag,
                    arm=mode,
                    n=len(subset),
                    medianRenderMs=round(median(subset), 3),
                    p95RenderMs=round(float(np.percentile(subset, 95)), 3),
                )
            )
    target = ROOT / "crop-timing.json"
    if not target.exists():
        study.write_once(
            target,
            dict(
                readingCap=900,
                excludes="common query encoding and existing 500-token index ranking",
                rows=timings,
                summary=summary,
            ),
        )
    print([z for z in summary if z["panel"] == "all"])


if __name__ == "__main__":
    run()
