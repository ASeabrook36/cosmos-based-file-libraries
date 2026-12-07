"""Verify all rendered heading experiment packets against archived files and original alternative proofs."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from demo.library_transfer.eval import study

from . import heading_only as headings
from . import score_packets, scoring, search, select


def run(base, dest):
    rows = []
    sizes = {}
    for panel in "AB":
        source, output = base / panel, dest / panel
        available = set(search.load(source / "search/available.json.gz"))
        projections = score_packets.build_receipt_index(source, available)
        manifest = study.read(output / "complete.json")
        sizes[panel] = manifest["compressedHeadingMapBytes"]
        for raw in study.read(source / "eval/claims.json"):
            claim, _ = score_packets.normalized_claim(raw)
            path = output / (claim["id"] + ".json.gz")
            assert manifest["packets"][claim["id"]] == study.filehash(path)
            for cap, packets in search.load(path)["cases"].items():
                values = {}
                for method, pkt in packets.items():
                    verified = score_packets.verify_packet(projections, pkt, int(cap))
                    score = scoring.assess(claim, verified["visible"], available, partial=verified["partial"])
                    values[method] = dict(
                        content=score["contentComplete"],
                        strict=score["withContextComplete"],
                        tokens=verified["sourceTokens"],
                        changed=pkt["sha256"] != packets[method.split("-")[0] + "-original"]["sha256"],
                        packagingMs=pkt["addPackagingMs"],
                        ms=verified["retrievalMs"],
                    )
                rows.append(dict(id=claim["id"], panel=panel, cohort=claim["cohort"], cap=int(cap), arms=values))
    assert len({r["id"] for r in rows}) * 2 == len(rows)
    summaries = {}
    for cap in (160, 900):
        for panel in ("A", "B", "pooled"):
            for cohort in sorted({r["cohort"] for r in rows}):
                sub = [
                    r
                    for r in rows
                    if r["cap"] == cap and (r["panel"] == panel or panel == "pooled") and r["cohort"] == cohort
                ]
                if not sub:
                    continue
                stats = {}
                for base_method in headings.BASES:
                    for variant in headings.VARIANTS:
                        method = base_method + "-" + variant
                        changes = defaultdict(list)
                        for r in sub:
                            cand, control = r["arms"][method], r["arms"][base_method + "-original"]
                            for endpoint in ("content", "strict"):
                                if cand[endpoint] is not None:
                                    changes[endpoint].append(int(cand[endpoint]) - int(control[endpoint]))
                        paired = {}
                        for k, vals in changes.items():
                            v = np.asarray(vals)
                            rng = np.random.default_rng(981423)
                            boot = rng.choice(v, (5000, len(v)), replace=True).mean(axis=1) * 100
                            paired[k] = dict(
                                wins=int(sum(v > 0)),
                                losses=int(sum(v < 0)),
                                paired95PP=np.quantile(boot, [0.025, 0.975]).tolist(),
                            )
                        arms = [r["arms"][method] for r in sub]
                        stats[method] = dict(
                            **{k: sum(a[k] is True for a in arms) for k in ("content", "strict", "changed")},
                            **{k: mean(a[k] for a in arms) for k in ("tokens", "packagingMs", "ms")},
                            paired=paired,
                        )
                summaries[f"{panel}/{cohort}/{cap}"] = dict(n=len(sub), methods=stats)
    search.store(dest / "graded.json.gz", rows)
    study.write_once(
        dest / "results.json",
        dict(
            summaries=summaries,
            compressedHeadingMapBytes=sizes,
            verifiedPackets=sum(len(r["arms"]) for r in rows),
            graded=study.filehash(dest / "graded.json.gz"),
        ),
    )
    for name, rating in summaries.items():
        if name.startswith("pooled/natural/"):
            print(name, rating["n"], {k: (v["content"], v["strict"]) for k, v in rating["methods"].items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, default=select.OUT)
    cli.add_argument("--output", type=Path, default=headings.OUT)
    args = cli.parse_args()
    run(args.input, args.output)
