"""Independent score and exact rendered-source verification after fixed paper tree retrieval."""

import gzip
import hashlib
import json
from collections import Counter
from statistics import mean, median

import numpy as np

from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_overviews.expanded_report import check_highlight
from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.score import evaluate, ranges
from demo.library_transfer.paper_overviews.select import OUT as PAPERS
from demo.library_transfer.reader.engine import tokens

from .nodes import Source
from .pack import Packet
from .trial import BUDGETS, DIRECT, OUT, TREES, seal

BROAD = {"paper contribution", "findings or method synthesis", "limitations or future work"}
ARMS = list(DIRECT) + list(TREES)


def score(q, data, gold):
    doc = PAPERS / "corpus" / data["doc"]
    assert sha(doc) == data["sourceSHA256"]
    text = doc.read_text().removesuffix("\n")
    src = Source(text)
    lines = text.splitlines()
    results = {}
    for k, p in data["views"].items():
        arm, cap = k.split("/")
        packet = Packet(src, data["doc"], int(cap))
        visible = "\n\n".join(packet.card(a, b) for a, b in p["ranges"])
        assert tokens(visible) == p["tokens"] <= int(cap)
        assert hashlib.sha256(visible.encode()).hexdigest() == p["sha256"]
        pieces = []
        for a, b in p["ranges"]:
            for n in range(src.line(a), src.line(b - 1) + 1):
                start = src.lines[n - 1]
                x, y = max(0, a - start), min(len(lines[n - 1]), b - start)
                if x < y:
                    pieces.append(
                        dict(start_line=n, end_line=n, start_char=x, end_char=y, text=text[start + x : start + y])
                    )
        rs = ranges(dict(sources=pieces), lines)
        val = evaluate(gold, rs, lines)
        val["highlights"] = check_highlight(gold, rs)
        events = p["trace"]
        full = [e for e in events if e["kind"] == "whole"]
        crop = [e for e in events if e["kind"] == "anchored excerpt"]
        expanded = [e for e in full if e["node"][0] < e["anchor"][0] or e["node"][1] > e["anchor"][1]]
        wide = [tokens(text[e["node"][0] : e["node"][1]]) for e in expanded]
        results[k] = dict(
            **val,
            tokens=p["tokens"],
            ms=p["rankMs"] + p["packMs"] + (data["queryEmbeddingMs"] if p["vectors"] else 0),
            rankMs=p["rankMs"],
            packMs=p["packMs"],
            vectors=p["vectors"],
            whole=len(full),
            anchored=len(crop),
            totalNodes=len(events),
            expanded=len(expanded),
            expandedTokens=wide,
            wholePaper=p["visibleChars"] == len(text),
        )
    return dict(
        id=q["id"],
        category=q["category"],
        split=q["split"],
        broad=q["category"] in BROAD,
        nested=data["nested"],
        docTokens=data["sourceTokens"],
        wholeCost=data["wholeDocumentCost"],
        results=results,
    )


def interval(ds):
    if not ds:
        return None
    rng = np.random.default_rng(20261206)
    arr = np.array(ds)
    return [
        round(float(x), 2)
        for x in np.percentile(100 * arr[rng.integers(0, len(ds), size=(4000, len(ds)))].mean(axis=1), [2.5, 97.5])
    ]


def main():
    seal()
    goldfile = PAPERS / "crossline-source-key.json"
    assert sha(goldfile) == json.loads((PAPERS / "crossline-source-lock.json").read_text())["keySHA256"]
    gold = json.loads(goldfile.read_text())
    qs = json.loads((PAPERS / "selection.json").read_text())["questions"]
    raw = [json.loads(gzip.decompress((OUT / "receipts" / (q["id"] + ".json.gz")).read_bytes())) for q in qs]
    results = [score(q, r, gold[q["id"]]) for q, r in zip(qs, raw, strict=True)]
    save(OUT / "scores.json", results)
    sections = [t for r in raw for t in r["authoredSizes"]]
    md = [
        "# Scientific papers at 900 and 5,500 evidence tokens",
        f"The 85 published human questions cover {sum(r['sourceTokens'] for r in raw):,} original paper tokens. "
        f"{sum(r['nested'] > 1 for r in raw)} papers supply nested heading paths. Median authored section size was "
        f"{median(sections):g} tokens, with a 90th percentile of {np.percentile(sections, 90):.0f}. "
        f"{sum(r['wholeDocumentCost'] <= 5500 for r in raw)} papers fit in one 5,500-token cited card. "
        f"{sum(r['matchedBoundariesEqual'] for r in raw)} papers share all true and synthetic boundaries. "
        "Question scope identifies the paper for every arm. One human source-highlight path must be completely "
        "visible. Fifteen questions lack a complete text label. Rendering and costs retain all 85.",
        "The fixed and authored direct readers rank the full content of each node and return it whole when affordable, "
        "using a common small search window for an anchored excerpt otherwise. Whole-only rows skip "
        "unaffordable nodes. "
        "Hierarchical readers share the same 190-token search leaves, then try their enclosing parents largest first. "
        "The titled-leaf version repeats the genuine section path for ranking. The matched tree moves exactly the same "
        "character-length subtrees and preserves their depths and fanout. It does not add artificial titles.",
    ]
    panels = {
        "all": results,
        "synthesis": [r for r in results if r["broad"]],
        "bounded lists": [r for r in results if not r["broad"]],
        "nested paths": [r for r in results if r["nested"] > 1],
        "flat sections": [r for r in results if r["nested"] == 1],
        "paper fits at 5500": [r for r in results if r["wholeCost"] <= 5500],
        "paper exceeds 5500": [r for r in results if r["wholeCost"] > 5500],
    }
    pairs = []
    for cap in BUDGETS:
        for label, group in panels.items():
            md.append(f"## {label.capitalize()} at {cap:,} tokens")
            cells = []
            for arm in ARMS:
                a = [r["results"][f"{arm}/{cap}"] for r in group]
                scores = []
                for metric in ("highlights", "paragraphs", "exactAnswers"):
                    v = [x[metric] for x in a if x[metric] is not None]
                    scores.append(f"{sum(v)}/{len(v)}")
                wide = [t for x in a for t in x["expandedTokens"]]
                cells.append(
                    [
                        arm,
                        *scores,
                        round(mean(x["tokens"] for x in a), 1),
                        sum(x["wholePaper"] for x in a),
                        f"{sum(x['whole'] > 0 for x in a)}/{sum(x['anchored'] > 0 for x in a)}",
                        f"{sum(x['expanded'] > 0 for x in a)} / {median(wide):g}" if wide else "0 / —",
                        round(median(x["ms"] for x in a), 2),
                    ]
                )
                for comp in ("fixed500", "fixed5000", "leafOnly", "matchedTree", "fixedTree"):
                    if arm == comp:
                        continue
                    valid = [
                        (r["results"][f"{arm}/{cap}"]["highlights"], r["results"][f"{comp}/{cap}"]["highlights"])
                        for r in group
                    ]
                    d = [int(x) - int(y) for x, y in valid if x is not None and y is not None]
                    pairs.append(
                        dict(
                            cap=cap,
                            group=label,
                            arm=arm,
                            control=comp,
                            n=len(d),
                            wins=d.count(1),
                            losses=d.count(-1),
                            pp=round(100 * mean(d), 2),
                            interval=interval(d),
                        )
                    )
            md.append(
                table(
                    [
                        "Reader",
                        "All highlights",
                        "Full paragraphs",
                        "Exact answers",
                        "Mean rendered tokens",
                        "Entire paper",
                        "Questions with whole / cropped node",
                        "Expanded / median whole parent tokens",
                        "Median query ms",
                    ],
                    cells,
                )
            )
    md.extend(
        [
            "## What the comparison measures",
            "Whole and cropped counts describe independent events. A question can contain both. Expansion means "
            "an intentionally opened whole node extends beyond its locator. Indexing elapsed includes all shared "
            "models and local cache hits. Query elapsed estimates add one locally measured question "
            "embedding, required "
            "rankings and the measured packet rendering. Served tokens include original citations and source text. "
            "The whole-node-only controls underfill when a ranked node exceeds the allowance. All "
            "remaining comparisons "
            "share the same maximum, with actual amounts displayed. Source alignment to a published highlight cannot "
            "establish answer-model accuracy or recognize every legitimate alternative proof. Within-file paper "
            "questions do not test corpus-wide routing. The original data supplies two general contribution questions.",
        ]
    )
    save(OUT / "paired.json", pairs)
    (OUT / "readout.md").write_text("\n\n".join(md) + "\n")
    physical = dict(
        papers=len(raw),
        ingestSeconds=sum(r["ingestSeconds"] for r in raw),
        sourceChars=sum(r["sourceChars"] for r in raw),
        rows={k: sum(r["nodes"][k] for r in raw) for k in raw[0]["nodes"]},
        paperMaxDepth=dict(Counter(r["nested"] for r in raw)),
        actualSectionSizes={str(x): float(np.percentile(sections, x)) for x in (0, 25, 50, 75, 90, 100)},
    )
    save(OUT / "physical.json", physical)
    print(physical)


if __name__ == "__main__":
    main()
