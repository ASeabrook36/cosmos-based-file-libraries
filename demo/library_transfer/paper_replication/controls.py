"""Original paragraph and token-preserving displaced-section controls, with no answer inputs."""

import hashlib
import time
from bisect import bisect_left
from collections import defaultdict, deque

import numpy as np

from demo.library_transfer.paper_tree.nodes import Node, sections, shuffled
from demo.library_transfer.paper_tree.pack import direct
from demo.library_transfer.reader.engine import Hybrid


def shifted(src):
    blocks, _ = sections(src)
    char, _ = shuffled(blocks)
    grid = [Node(bisect_left(src.chars, n.lo), bisect_left(src.chars, n.hi), n.path, n.depth) for n in blocks]
    fake, _ = shuffled(grid)
    token = [Node(src.chars[n.lo], src.chars[n.hi]) for n in fake]
    # Each physical prose paragraph stays intact, along with its immediately preceding header lines.
    # A source heading with an empty body gives a zero-length placebo row, preserving vector-row count.
    lookup = defaultdict(deque)
    for n in blocks:
        num = sum(bool(v.strip()) and not v.startswith("#") for v in src.text[n.lo : n.hi].splitlines())
        lookup[n.path, n.hi - n.lo].append(num)
    counts = [lookup[n.path, n.hi - n.lo].popleft() for n in char]
    cuts = [0]
    for i, line in enumerate(src.text.splitlines()):
        if line.strip() and not line.startswith("#"):
            cuts.append(src.lines[i + 1] if i + 1 < len(src.lines) else len(src.text))
    cuts[-1] = len(src.text)
    assert sum(counts) == len(cuts) - 1 and len(blocks) == len(char) == len(token) == len(counts)
    idx = 0
    paragraphs = []
    for c in counts:
        paragraphs.append(Node(cuts[idx], cuts[idx + c]))
        idx += c
    assert paragraphs[0].lo == 0 and paragraphs[-1].hi == len(src.text)
    return {"tokenMatchedSection": token, "paragraphMatchedSection": paragraphs}, sum(c == 0 for c in counts)


def views(src, doc, question, encoder):
    items, empty = shifted(src)
    leaves = src.windows(190, 20)
    leaf = Hybrid([src.text[n.lo : n.hi] for n in leaves], encoder)
    start = time.perf_counter()
    vector = encoder.encode([question], cache=False)[0]
    embedded = 1000 * (time.perf_counter() - start)
    start = time.perf_counter()
    order = np.argsort(-leaf.scores(question, vector), kind="stable")
    leaf_ms = 1000 * (time.perf_counter() - start)
    loc = [leaves[i] for i in order]
    leaf.db.close()
    results = {}
    for name, nodes in items.items():
        ix = Hybrid([src.text[n.lo : n.hi] for n in nodes], encoder)
        start = time.perf_counter()
        rank = np.argsort(-ix.scores(question, vector), kind="stable")
        rank_ms = 1000 * (time.perf_counter() - start)
        for cap in (900, 5500):
            start = time.perf_counter()
            p = direct(src, doc, cap, nodes, rank, loc, False)
            ms = 1000 * (time.perf_counter() - start)
            visible = "\n\n".join(p.parts)
            results[f"{name}/{cap}"] = dict(
                ranges=p.spans,
                trace=p.trace,
                tokens=p.used,
                sha256=hashlib.sha256(visible.encode()).hexdigest(),
                rankMs=rank_ms + leaf_ms,
                packMs=ms,
                vectors=len(nodes) + len(leaves),
                visibleChars=sum(b - a for a, b in p.spans),
            )
        ix.db.close()
    return results, dict(
        emptyShiftedParagraphRows=empty, queryEmbeddingMs=embedded, sections=len(next(iter(items.values())))
    )
