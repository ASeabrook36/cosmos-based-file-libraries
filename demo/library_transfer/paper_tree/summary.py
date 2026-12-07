"""Condense the frozen hierarchy trial into paired differences, actual costs and source examples."""

import gzip
import json
from statistics import mean, median

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save
from demo.library_transfer.reader.engine import tokens

from .nodes import Source, sections
from .score import ARMS, interval
from .trial import BUDGETS, OUT, PAPERS


def count(xs):
    return f"{sum(xs)}/{len(xs)}"


def compare(group, key, other):
    pair = [(r["results"][key]["highlights"], r["results"][other]["highlights"]) for r in group]
    ds = [int(x) - int(y) for x, y in pair if x is not None and y is not None]
    return dict(
        n=len(ds), wins=ds.count(1), losses=ds.count(-1), points=round(100 * mean(ds), 2), interval=interval(ds)
    )


def sample(group, cap, a, b, qmap):
    eligible = [
        r
        for r in group
        if r["results"][f"{a}/{cap}"]["highlights"] is True and r["results"][f"{b}/{cap}"]["highlights"] is False
    ]
    if not eligible:
        return None
    r = min(eligible, key=lambda v: v["id"])
    q = qmap[r["id"]]
    raw = json.loads(gzip.decompress((OUT / "receipts" / (r["id"] + ".json.gz")).read_bytes()))
    text = (PAPERS / "corpus" / raw["doc"]).read_text().removesuffix("\n")
    src = Source(text)
    blocks, _ = sections(src)
    arms = {}
    for arm in (a, b):
        v = raw["views"][f"{arm}/{cap}"]
        events = []
        for e in v["trace"][:3]:
            st, en = e["node"]
            mid = sum(e["anchor"]) // 2
            label = next(x.path for x in blocks if x.lo <= mid < x.hi)
            events.append(
                dict(
                    kind=e["kind"],
                    parentSourceTokens=tokens(text[st:en]),
                    locatorSection=label,
                    addedLineRanges=[[src.line(lo), src.line(hi - 1)] for lo, hi in e["added"]],
                )
            )
        arms[arm] = dict(tokens=v["tokens"], events=events)
    return dict(
        id=r["id"],
        paper=q["paper"],
        question=q["question"],
        questionCategory=q["category"],
        cap=cap,
        successful=a,
        uncovered=b,
        firstThreeDisplays=arms,
    )


def main():
    rows = json.loads((OUT / "scores.json").read_text())
    phys = json.loads((OUT / "physical.json").read_text())
    qs = {q["id"]: q for q in json.loads((PAPERS / "selection.json").read_text())["questions"]}
    groups = {
        "all": rows,
        "synthesis": [r for r in rows if r["broad"]],
        "bounded lists": [r for r in rows if not r["broad"]],
        "paper fits 5500": [r for r in rows if r["wholeCost"] <= 5500],
        "paper exceeds 5500": [r for r in rows if r["wholeCost"] > 5500],
        "depth one": [r for r in rows if r["nested"] == 1],
        "nested": [r for r in rows if r["nested"] > 1],
        "original train": [r for r in rows if r["split"] == "train"],
        "original dev": [r for r in rows if r["split"] == "dev"],
    }
    head = [
        "# How large should an indexed or displayed paper unit be?",
        "Eighty-five distinct public papers each received one independently published human question. "
        "The paper identity was known. Seventy questions have fully located textual highlights and 15 "
        "remain in the operational denominator. "
        "Twenty-two scorable questions concern contributions, limitations or findings, while 48 ask for bounded lists. "
        "Two of the questions ask for a general paper contribution. The heading structure in the "
        "original QASPER data supplies some nested paths.",
        "## Retrieval and rendering are distinct choices",
        "Fixed and authored direct readers rank a complete unit. The local encoder includes all of a "
        "large unit through successive short model passes. "
        "The tree first ranks 190-token source passages and opens an affordable enclosing parent. The "
        "matched tree keeps the same sizes and shapes but moves the boundaries. "
        "All displays contain exact original text. A source score requires every human-highlighted "
        "span in one accepted annotation to appear in the same display.",
    ]
    cells = []
    for arm in ARMS:
        z = [arm]
        for cap in BUDGETS:
            vals = [r["results"][f"{arm}/{cap}"] for r in rows]
            correct = [a["highlights"] for a in vals if a["highlights"] is not None]
            z += [count(correct), round(mean(a["tokens"] for a in vals)), round(median(a["ms"] for a in vals), 1)]
        cells.append(z)
    head += [
        table(
            ["Reader", "Proofs at 900", "Mean tokens", "Median ms", "Proofs at 5,500", "Mean tokens", "Median ms"],
            cells,
        ),
        "## What changes when only the returned parent changes?",
        table(
            ["Sample", "Budget", "Reader vs comparator", "Gains / losses", "Difference [95% paper-level interval]"],
            [
                [label, cap, f"{a} vs {b}", f"{v['wins']} / {v['losses']}", f"{v['points']} {v['interval']}"]
                for label, g in groups.items()
                for cap in BUDGETS
                for a, b in (
                    [
                        ("authorTree", "matchedTree"),
                        ("authorTree", "fixedTree"),
                        ("authorTree", "leafOnly"),
                        ("authorTree", "fixed500"),
                        ("fixed5000", "fixed500"),
                        ("authorSection", "matchedSection"),
                        ("authorTree", "authorTitledLeafTree"),
                    ]
                    if label == "all"
                    else [("authorTree", "matchedTree")]
                )
                for v in [compare(g, f"{a}/{cap}", f"{b}/{cap}")]
            ],
        ),
        "## Index and serving costs",
        f"The single local indexing pass spent {phys['ingestSeconds']:.1f} wall seconds building all shared indexes. "
        "Original vectors use 384 float32 numbers per row. Citation metadata, lexical full-text and "
        "source strings take additional storage. "
        "A direct anchored reader searches its large-unit index plus the common locator. A tree "
        "searches only its locator vectors and consults its stored parent ranges. "
        "One scoped question was timed in each paper. Shared CPU load and filesystem caching affect timings.",
        table(
            ["Index", "Searchable rows across 85 files", "Vector bytes at float32"],
            [[k, v, 4 * 384 * v] for k, v in phys["rows"].items()],
        ),
        "## How often did a whole parent open?",
        table(
            [
                "Reader",
                "Cap",
                "At least one full expansion / 85",
                "Questions with a crop / 85",
                "Median whole expanded size",
                "P90 whole expanded size",
                "Max whole expanded size",
            ],
            [
                [
                    arm,
                    cap,
                    sum(v["expanded"] > 0 for v in vals),
                    sum(v["anchored"] > 0 for v in vals),
                    round(median(sizes)),
                    round(np.percentile(sizes, 90)),
                    max(sizes),
                ]
                for arm in ("authorTree", "authorTitledLeafTree", "matchedTree", "fixedTree")
                for cap in BUDGETS
                for vals in [[r["results"][f"{arm}/{cap}"] for r in rows]]
                for sizes in [[x for v in vals for x in v["expandedTokens"]]]
                if sizes
            ],
        ),
        "## The two general contribution questions",
        table(
            ["Original question", "Paper", "Budget", "190 leaf", "500", "5,000", "Section", "Parent tree"],
            [
                [
                    qs[r["id"]]["question"],
                    qs[r["id"]]["title"],
                    cap,
                    *[
                        {True: "Full proof", False: "Incomplete", None: "Unmapped"}[
                            r["results"][f"{arm}/{cap}"]["highlights"]
                        ]
                        for arm in ("leafOnly", "fixed500", "fixed5000", "authorSection", "authorTree")
                    ],
                ]
                for r in rows
                if r["category"] == "paper contribution"
                for cap in BUDGETS
            ],
        ),
        "[Full subgroup tables](readout.md) · [Matched pairs](paired.json) · "
        "[Original question examples](examples.json) · [Local storage](storage.md) · "
        "[Equal source-token-sized subtrees](token-match.md) · [Whole-document and budget rules](budget-policy.md)",
    ]
    examples = [
        v
        for cap in BUDGETS
        for a, b in [
            ("authorTree", "matchedTree"),
            ("matchedTree", "authorTree"),
            ("authorTree", "leafOnly"),
            ("leafOnly", "authorTree"),
        ]
        if (v := sample(rows, cap, a, b, qs))
    ]
    save(OUT / "examples.json", examples)
    (OUT / "summary.md").write_text("\n\n".join(head) + "\n")


if __name__ == "__main__":
    main()
