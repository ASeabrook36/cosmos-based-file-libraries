"""Score the independently frozen heading/multi-paragraph source map with identical packets."""

import json
import statistics
from collections import Counter

import numpy as np

from demo.library_transfer.reader.engine import tokens

from .freeze import save, sha
from .score import evaluate, ranges
from .select import OUT


def check_highlight(anns, intervals):
    valid = [a for a in anns if a["eligible"]["highlights"]]
    if not valid:
        return None

    def covers(c):
        n, start, stop = c
        return any(a <= start and b >= stop for a, b in intervals[n])

    return any(all(any(all(covers(c) for c in chain) for chain in opts) for opts in a["chains"]) for a in valid)


def size(anns, lines):
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    text = "\n".join(lines)
    result = None
    for ann in anns:
        if not ann["eligible"]["highlights"]:
            continue
        groups = [
            [(offsets[chain[0][0] - 1] + chain[0][1], offsets[chain[-1][0] - 1] + chain[-1][2]) for chain in opts]
            for opts in ann["chains"]
        ]
        for start in {x for gs in groups for x, _ in gs}:
            ends = [min((b for a, b in group if a >= start), default=None) for group in groups]
            if None not in ends:
                w = tokens(text[start : max(ends)])
                result = w if result is None else min(w, result)
    return result


def main(geometry_only=False):
    lock = json.loads((OUT / "crossline-source-lock.json").read_text())
    assert lock["keySHA256"] == sha(OUT / "crossline-source-key.json")
    key = json.loads((OUT / "crossline-source-key.json").read_text())
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    census = []
    results = []
    names = ["flat", "nearby", "raw425_neighbor", "structure", "diverseFlat", "indexedSections", "abstractThenFlat"]
    for r in rows:
        doc = r["paper"] + ".md"
        lines = (OUT / "corpus" / doc).read_text().splitlines()
        anns = key[r["id"]]
        span = size(anns, lines)
        band = next(
            (n for n in (190, 425, 900) if span is not None and span <= n), "dispersed" if span else "unavailable"
        )
        census.append(dict(id=r["id"], split=r["split"], category=r["category"], width=span, band=band))
        if geometry_only:
            continue
        pkt = json.loads((OUT / "receipts" / (r["id"] + ".json")).read_text())["views"]
        arms = {}
        for k, v in pkt.items():
            rs = ranges(v, lines)
            sc = evaluate(anns, rs, lines)
            sc["highlights"] = check_highlight(anns, rs)
            arms[k] = dict(**sc, tokens=v["tokens"], ms=v["retrievalMs"])
        results.append(dict(id=r["id"], category=r["category"], split=r["split"], band=band, arms=arms))
    save(OUT / "crossline-geometry.json", census)
    print(dict(Counter(x["band"] for x in census)))
    if geometry_only:
        return
    save(OUT / "crossline-scores.json", results)
    md = [
        "# Exact evidence with original heading and paragraph-spanning coordinates",
        "",
        (
            "Each cell divides successful cases by cases with the specified human source annotation. "
            "Fifteen of the 85 selected questions lack a complete located textual highlight path. "
            "The unmodified first source map and every original packet remain available."
        ),
        "",
    ]
    broad = {"paper contribution", "findings or method synthesis", "limitations or future work"}
    groups = {
        "All": results,
        "Findings, limitations and contributions": [r for r in results if r["category"] in broad],
        "Bounded lists": [r for r in results if r["category"] not in broad],
        "Train": [r for r in results if r["split"] == "train"],
        "Dev": [r for r in results if r["split"] == "dev"],
        "One 190-token span": [r for r in results if r["band"] == 190],
        "Requires more than 190 contiguous tokens": [r for r in results if r["band"] in (425, 900, "dispersed")],
    }
    for label, group in groups.items():
        md.extend(
            [
                "## " + label,
                "",
                f"{len(group)} original questions.",
                "",
                (
                    "| Reader | Entire human highlight proof | Every complete source paragraph | "
                    "All human paragraph locations | All exact extractive answer spans | "
                    "Mean packet tokens | Median local query ms |"
                ),
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for k in names:
            a = [r["arms"][k] for r in group]
            metrics = []
            for m in ("highlights", "paragraphs", "locations", "exactAnswers"):
                vals = [x[m] for x in a if x[m] is not None]
                metrics.append(f"{sum(vals)}/{len(vals)}")
            md.append(
                "| "
                + " | ".join(
                    [
                        k,
                        *metrics,
                        f"{statistics.mean(x['tokens'] for x in a):.1f}",
                        f"{statistics.median(x['ms'] for x in a):.1f}",
                    ]
                )
                + " |"
            )
        md.append("")
    pair_rows = []
    md.extend(
        [
            "## Paired exact-highlight differences",
            "",
            "Intervals use 20,000 paired paper-level bootstrap draws, seed 20261206. No multiplicity adjustment.",
            "",
            "| Reader | Compared with | Gains | Losses | Difference in percentage points | 95% interval |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for candidate in names[3:]:
        for base in ("flat", "nearby", "raw425_neighbor", "diverseFlat"):
            if candidate == base:
                continue
            papers = [r for r in results if r["arms"][candidate]["highlights"] is not None]
            diff = np.array(
                [int(r["arms"][candidate]["highlights"]) - int(r["arms"][base]["highlights"]) for r in papers]
            )
            sims = np.random.default_rng(20261206).choice(diff, (20000, len(diff)), replace=True).mean(axis=1)
            lo, hi = np.quantile(sims, [0.025, 0.975]) * 100
            wins, losses = int((diff == 1).sum()), int((diff == -1).sum())
            md.append(f"| {candidate} | {base} | {wins} | {losses} | {diff.mean() * 100:.1f} | {lo:.1f} to {hi:.1f} |")
            pair_rows.append(
                dict(candidate=candidate, baseline=base, win=wins, loss=losses, n=len(diff), lower=lo, upper=hi)
            )
    save(OUT / "crossline-pairs.json", pair_rows)
    (OUT / "crossline-readout.md").write_text("\n".join(md) + "\n")
    print("\n".join(md[:16]))


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--geometry-only", action="store_true")
    main(p.parse_args().geometry_only)
