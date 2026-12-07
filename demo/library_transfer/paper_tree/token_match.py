"""Match the complete parent size distribution in source tokens, using the frozen leaf ranks and renderer."""

import gzip
import hashlib
import json
from bisect import bisect_left
from statistics import mean

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

from .nodes import Node, Source, sections, shuffled
from .pack import tree
from .score import BROAD, interval, score
from .storage import CachedRows
from .trial import BUDGETS, HERE, OUT, PAPERS


def seal():
    save(
        OUT / "token-match-lock.json",
        dict(
            rule="Reverse sibling subtrees using exact token-grid length/depth "
            "multisets. All five coverage/operating checks are relative to frozen ordinary, true and character-matched "
            "parent receipts, with identical 190-token source locator ranks and exact rendering.",
            primary=sha(OUT / "lock.json"),
            implementation=sha(HERE / "token_match.py"),
        ),
    )


def tokenmatched(src, blocks):
    ts = [Node(bisect_left(src.chars, n.lo), bisect_left(src.chars, n.hi), n.path, n.depth) for n in blocks]
    assert all(n.hi > n.lo for n in ts)
    _, fake = shuffled(ts)
    return [Node(src.chars[n.lo], src.chars[n.hi], n.path, n.depth) for n in fake]


def packet(src, doc, cap, locs, parents):
    p = tree(src, doc, cap, locs, parents)
    visible = "\n\n".join(p.parts)
    return dict(
        tokens=p.used,
        ranges=p.spans,
        trace=p.trace,
        sha256=hashlib.sha256(visible.encode()).hexdigest(),
        visibleChars=sum(b - a for a, b in p.spans),
        vectors=len(locs),
        packMs=0,
        rankMs=0,
    )


def main():
    seal()
    scores = {r["id"]: r for r in json.loads((OUT / "scores.json").read_text())}
    keys = json.loads((PAPERS / "crossline-source-key.json").read_text())
    qs = json.loads((PAPERS / "selection.json").read_text())["questions"]
    cache = CachedRows()
    results = []
    with DenseEncoder(CACHE) as encoder:
        for q in qs:
            raw = json.loads(gzip.decompress((OUT / "receipts" / (q["id"] + ".json.gz")).read_bytes()))
            doc = raw["doc"]
            txt = (PAPERS / "corpus" / doc).read_text().removesuffix("\n")
            src = Source(txt)
            blocks, auth = sections(src)
            _, char_fake = shuffled(blocks)
            fake = tokenmatched(src, blocks)

            def width(n, grid=src.chars):
                return bisect_left(grid, n.hi) - bisect_left(grid, n.lo)

            true_widths = sorted((n.depth, width(n)) for n in auth)
            fake_widths = sorted((n.depth, width(n)) for n in fake)
            assert len(true_widths) == len(fake_widths)
            offsets = [abs(x[1] - y[1]) for x, y in zip(true_widths, fake_widths, strict=True)]
            assert max(offsets) <= 2 and all(x[0] == y[0] for x, y in zip(true_widths, fake_widths, strict=True))
            leaves = src.windows(190, 20)
            ind = Hybrid([txt[n.lo : n.hi] for n in leaves], cache)
            vector = encoder.encode([q["question"]], cache=False)[0]
            rank = np.argsort(-ind.scores(q["question"], vector), kind="stable")
            locs = [leaves[i] for i in rank]
            ind.db.close()
            vs = {}
            for cap in BUDGETS:
                for arm, parents in [("authorTree", auth), ("matchedTree", char_fake)]:
                    rebuilt = packet(src, doc, cap, locs, parents)
                    assert rebuilt["sha256"] == raw["views"][f"{arm}/{cap}"]["sha256"]
                vs[f"tokenMatchedTree/{cap}"] = packet(src, doc, cap, locs, fake)
            vals = score(q, {**raw, "views": vs}, keys[q["id"]])["results"]
            for result in vals.values():
                # The synthetic control reuses a cached rank. No new timing was measured here.
                for field in ("ms", "rankMs", "packMs"):
                    result.pop(field)
            results.append(
                dict(
                    id=q["id"],
                    group="synthesis" if q["category"] in BROAD else "bounded lists",
                    maxWidthError=max(offsets),
                    meanWidthError=mean(offsets),
                    results=vals,
                )
            )
    cache.db.close()
    measures = []
    for label, group in [
        ("all", results),
        ("synthesis", [r for r in results if r["group"] == "synthesis"]),
        ("bounded lists", [r for r in results if r["group"] == "bounded lists"]),
    ]:
        for cap in BUDGETS:
            for arm in ("authorTree", "matchedTree", "fixedTree", "leafOnly", "fixed500"):
                actual = [scores[r["id"]]["results"][f"{arm}/{cap}"] for r in group]
                placebo = [r["results"][f"tokenMatchedTree/{cap}"] for r in group]
                v = [
                    (int(a["highlights"]), int(b["highlights"]))
                    for a, b in zip(actual, placebo, strict=True)
                    if a["highlights"] is not None
                ]
                d = [a - b for a, b in v]
                measures.append(
                    dict(
                        group=label,
                        cap=cap,
                        arm=arm,
                        n=len(d),
                        actual=sum(a for a, b in v),
                        matched=sum(b for a, b in v),
                        gains=d.count(1),
                        losses=d.count(-1),
                        pp=round(100 * mean(d), 2),
                        interval=interval(d),
                        tokens=round(mean(a["tokens"] for a in actual)),
                        matchedTokens=round(mean(a["tokens"] for a in placebo)),
                    )
                )
    save(OUT / "token-match-results.json", dict(rows=results, comparisons=measures))
    md = [
        "# Leaf expansion with source-token-matched counterfeit boundaries",
        f"This second control moves genuine subtrees using their lengths on the cl100k token grid. It retains the "
        f"original depths and branching structure. The largest difference in the sorted size vectors was "
        f"{max(r['maxWidthError'] for r in results)} tokens across 85 papers. Original and character-matched "
        "hierarchical displays exactly replayed at both budgets before this comparison. Differences are measured "
        "against the token-matched counterfeit tree.",
        table(
            [
                "Group",
                "Budget",
                "Reader",
                "Proofs vs token-matched / N",
                "Gain / loss",
                "Net pp [95%]",
                "Mean tokens vs matched",
            ],
            [
                [
                    v["group"],
                    v["cap"],
                    v["arm"],
                    f"{v['actual']} vs {v['matched']} / {v['n']}",
                    f"{v['gains']} / {v['losses']}",
                    f"{v['pp']} {v['interval']}",
                    f"{v['tokens']} vs {v['matchedTokens']}",
                ]
                for v in measures
            ],
        ),
    ]
    (OUT / "token-match.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    import sys

    if "--seal" in sys.argv:
        seal()
    else:
        main()
