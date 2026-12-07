"""Test source preservation, exact keyed evidence and added-source yield on seven already-opened panels."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer import analysis
from demo.library_transfer.allocator.history import STUDIES, Original
from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_outcomes import validate_labels
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder, Engine

from .engine import EvidenceExpansion, locator


def evaluate(tag, folder, sub, historical, algorithm):
    rows = []
    with DenseEncoder("/private/tmp/fli-raw-confirmation.sqlite") as encoder:
        e = Engine(folder / sub, encoder)
        raw = RawReader(e)
        try:
            allocator = EvidenceExpansion(e)
            originals = {d: Original(lines) for d, lines in e.lines.items()}
            qs = study.read(folder / "gold.json")
            previous = None if historical else {q["id"]: q for q in study.read(study.root_for(tag) / "packets.json")}
            for q in qs:
                groups, plans = allocator.plans(q["question"], raw)
                key = (
                    [[(v["document"], originals[v["document"]].matches(v)) for v in f["evidence"]] for f in q["facts"]]
                    if historical
                    else None
                )
                for arm, plan in plans.items():
                    seed = e._pack(plan, 900)
                    if arm == "structure" and previous:
                        assert (
                            seed["text"] == previous[q["id"]]["structure"]["text"]
                            and seed["sources"] == previous[q["id"]]["structure"]["sources"]
                        )
                    start = perf_counter()
                    grown = (
                        allocator.expand(seed, groups)
                        if algorithm == "rerender"
                        else allocator.expand_append(seed, groups)
                    )
                    ms = (perf_counter() - start) * 1000
                    validate_labels(grown, e.lines)
                    assert {locator(r) for r in seed["sources"]} <= {locator(r) for r in grown["sources"]}
                    flags = []
                    for view in (seed, grown):
                        if key:
                            by_doc = defaultdict(list)
                            for s in view["sources"]:
                                by_doc[s["document"]].append(s)
                            flags.append(
                                all(all(originals[d].included(matches, by_doc[d]) for d, matches in f) for f in key)
                            )
                        else:
                            flags.append(analysis.packet_result(q, view, e.lines).get("wholeWitnessesExposed"))
                    assert not flags[0] or flags[1], (tag, q["id"], arm)
                    rows.append(
                        dict(
                            panel=tag,
                            id=q["id"],
                            seed=arm,
                            original=seed["tokens"],
                            compacted=grown["seedAfterLocationCompaction"],
                            final=grown["tokens"],
                            addedSourceSlices=grown["addedSourceSlices"],
                            addedUnits=grown["addedUnits"],
                            previousEvidence=flags[0],
                            newEvidence=flags[1],
                            augmentationMs=ms,
                        )
                    )
        finally:
            raw.close()
            e.close()
    return rows


def summary(rows):
    keyed = [r for r in rows if r["previousEvidence"] is not None]
    return dict(
        n=len(rows),
        keyed=len(keyed),
        originalComplete=sum(r["previousEvidence"] for r in keyed),
        grownComplete=sum(r["newEvidence"] for r in keyed),
        anyAdditionalSource=sum(r["addedSourceSlices"] > 0 for r in rows),
        meanOriginalTokens=round(mean(r["original"] for r in rows), 1),
        meanAfterCompactingOnly=round(mean(r["compacted"] for r in rows), 1),
        meanFinalTokens=round(mean(r["final"] for r in rows), 1),
        meanAddedAtoms=round(mean(r["addedSourceSlices"] for r in rows), 2),
        medianAugmentationMs=round(median(r["augmentationMs"] for r in rows), 2),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--only", nargs="*")
    p.add_argument("--algorithm", choices=("rerender", "append"), default="append")
    args = p.parse_args()
    panels = [(tag, study.ROOT / "demo" / tag, sub, True) for tag, sub in STUDIES.items()]
    for tag in ("primary", "external-a"):
        d = study.read(study.root_for(tag) / "design.json")
        panels.append((tag, study.ROOT / d["fixture"], "corpus", False))
    rows = []
    for tag, folder, sub, historical in panels:
        if args.only and tag not in args.only:
            continue
        rows.extend(evaluate(tag, folder, sub, historical, args.algorithm))
    arms = sorted({r["seed"] for r in rows})
    totals = {a: summary([r for r in rows if r["seed"] == a]) for a in arms}
    perpanel = {
        t: {a: summary([r for r in rows if r["panel"] == t and r["seed"] == a]) for a in arms}
        for t in sorted({r["panel"] for r in rows})
    }
    study.write_once(
        args.out,
        dict(
            algorithm=args.algorithm,
            actualAllowance=900,
            allSourceLocatorsVerified=True,
            developmentOnly=True,
            summary=totals,
            byPanel=perpanel,
            rows=rows,
        ),
    )
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
