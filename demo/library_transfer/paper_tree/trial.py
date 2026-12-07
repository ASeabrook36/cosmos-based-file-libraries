"""Frozen corpus-only public paper hierarchy trial. Never loads answers or source gold before retrieval."""

import gzip
import hashlib
import json
import time
from itertools import pairwise
from pathlib import Path

import numpy as np

from demo.library_transfer.paper_overviews.freeze import save, sha
from demo.library_transfer.paper_overviews.select import OUT as PAPERS
from demo.library_transfer.paper_overviews.trial import CACHE
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

from .nodes import Node, Source, sections, shuffled
from .pack import Packet, direct, tree

HERE = Path(__file__).parent
OUT = PAPERS / "hierarchy"
BUDGETS = (900, 5500)
DIRECT = {
    "fixed500": "f500",
    "fixed5000": "f5000",
    "authorSection": "section",
    "authorSectionTitled": "tsection",
    "matchedSection": "synth",
    "authorAllLevels": "alllevels",
    "wholeAuthorAllLevels": "alllevels",
    "paperIfFitsElse500": "f500",
    "leafOnly": "leaf",
    "wholeFixed500": "f500",
    "wholeFixed5000": "f5000",
    "wholeAuthorSection": "section",
}
TREES = ("fixedTree", "matchedTree", "authorTree", "authorTitledLeafTree")


def seal():
    inputs = [HERE / f for f in ("protocol.md", "trial.py", "nodes.py", "pack.py", "score.py")]
    source = [PAPERS / f for f in ("selection.json", "freeze.json", "crossline-source-lock.json")]
    save(
        OUT / "lock.json",
        dict(
            code={f.name: sha(f) for f in inputs},
            published={f.name: sha(f) for f in source},
            budgets=BUDGETS,
            directArms=DIRECT,
            treeArms=TREES,
        ),
    )


def build(src, encoder):
    blocks, authored = sections(src)
    shuffled_blocks, synthetic = shuffled(blocks)
    assert sorted(n.hi - n.lo for n in blocks) == sorted(n.hi - n.lo for n in shuffled_blocks)
    assert sorted((n.hi - n.lo, n.depth) for n in authored) == sorted((n.hi - n.lo, n.depth) for n in synthetic)
    leaf = src.windows(190, 20)
    f500 = src.windows(500, 50)
    f5000 = src.windows(5000, 500)

    def getpath(n):
        p = (n.lo + n.hi) // 2
        return next(b.path for b in blocks if b.lo <= p < b.hi)

    leaves_with_path = [Node(n.lo, n.hi, getpath(n), n.depth) for n in leaf]
    units = dict(
        leaf=leaf,
        f500=f500,
        f5000=f5000,
        section=blocks,
        synth=shuffled_blocks,
        tleaf=leaves_with_path,
        tsection=blocks,
        alllevels=authored,
    )
    indexes = {}
    for key, rows in units.items():
        texts = [
            (" > ".join(n.path) + "\n" if key in ("tleaf", "tsection") else "") + src.text[n.lo : n.hi] for n in rows
        ]
        indexes[key] = Hybrid(texts, encoder)
    tree_sets = dict(
        fixedTree=src.windows(5000) + src.windows(500),
        matchedTree=synthetic,
        authorTree=authored,
        authorTitledLeafTree=authored,
    )
    return units, indexes, tree_sets, blocks, authored


def one(q, encoder, ordinal):
    doc = q["paper"] + ".md"
    f = PAPERS / "corpus" / doc
    data = f.read_text().removesuffix("\n")
    src = Source(data)
    assert sha(f) == json.loads((PAPERS / "freeze.json").read_text())["corpus/" + doc]
    start = time.perf_counter()
    units, indexes, tree_sets, blocks, authored = build(src, encoder)
    ingestion = time.perf_counter() - start
    start = time.perf_counter()
    vector = encoder.encode([q["question"]], cache=False)[0]
    emb_ms = 1000 * (time.perf_counter() - start)
    rank, rank_ms = {}, {}
    for k, ind in indexes.items():
        t = time.perf_counter()
        rank[k] = list(map(int, np.argsort(-ind.scores(q["question"], vector), kind="stable")))
        rank_ms[k] = 1000 * (time.perf_counter() - t)
    arms = list(DIRECT) + list(TREES)
    views = {}
    arms = arms[ordinal % len(arms) :] + arms[: ordinal % len(arms)]
    for cap in BUDGETS:
        for arm in arms:
            t = time.perf_counter()
            if arm in DIRECT:
                key = DIRECT[arm]
                locator = [units["leaf"][j] for j in rank["leaf"]]
                strict = arm.startswith("whole")
                paper = Node(0, len(data))
                packet = Packet(src, doc, cap)
                if arm == "paperIfFitsElse500" and packet.full(paper, paper):
                    used_keys = set()
                else:
                    packet = direct(src, doc, cap, units[key], rank[key], locator, strict)
                    used_keys = {key} if strict else {key, "leaf"}
            else:
                key = "tleaf" if arm == "authorTitledLeafTree" else "leaf"
                locator = [units[key][j] for j in rank[key]]
                packet = tree(src, doc, cap, locator, tree_sets[arm])
                used_keys = {key}
            elapsed = 1000 * (time.perf_counter() - t)
            visible = "\n\n".join(packet.parts)
            assert tokens(visible) == packet.used <= cap
            for (_, last), (nxt, _) in pairwise(sorted(packet.spans)):
                assert last <= nxt
            views[f"{arm}/{cap}"] = dict(
                ranges=packet.spans,
                trace=packet.trace,
                tokens=packet.used,
                sha256=hashlib.sha256(visible.encode()).hexdigest(),
                rankMs=sum(rank_ms[k] for k in used_keys),
                packMs=elapsed,
                vectors=sum(len(units[k]) for k in used_keys),
                visibleChars=sum(b - a for a, b in packet.spans),
            )
    for idx in indexes.values():
        idx.db.close()
    return dict(
        id=q["id"],
        doc=doc,
        sourceSHA256=sha(f),
        sourceTokens=tokens(data),
        sourceChars=len(data),
        wholeDocumentCost=tokens(f"[{doc}:L1-L{len(src.lines)}]\n" + data),
        sections=len(blocks),
        nested=max(n.depth for n in authored),
        nodes={k: len(v) for k, v in units.items()},
        authoredSizes=[tokens(data[n.lo : n.hi]) for n in blocks],
        matchedBoundariesEqual=sorted((n.lo, n.hi) for n in authored)
        == sorted((n.lo, n.hi) for n in tree_sets["matchedTree"]),
        ingestSeconds=ingestion,
        queryEmbeddingMs=emb_ms,
        views=views,
    )


def main():
    seal()
    rows = json.loads((PAPERS / "selection.json").read_text())["questions"]
    out = OUT / "receipts"
    out.mkdir(exist_ok=True)
    with DenseEncoder(CACHE) as enc:
        for i, q in enumerate(rows):
            target = out / (q["id"] + ".json.gz")
            if target.exists():
                continue
            res = one(q, enc, i)
            b = json.dumps(res, separators=(",", ":")).encode()
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(b, mtime=0))
            tmp.rename(target)
            print(f"{i + 1}/{len(rows)} papers, {res['ingestSeconds']:.2f}s index, {res['nested']} levels", flush=True)


if __name__ == "__main__":
    main()
