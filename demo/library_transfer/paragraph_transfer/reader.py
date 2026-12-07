"""Build genuinely aligned and exact-size displaced source units without question or evidence labels."""

import bisect
import re

from demo.library_transfer.paper_tree.nodes import Node
from demo.library_transfer.reader.engine import tokens


def build(src, units):
    words = list(re.finditer(r"\S+", src.text))
    starts = [m.start() for m in words]
    counts = [bisect.bisect_left(starts, b) - bisect.bisect_left(starts, a) for a, b in units]
    sizes = [n for n in counts if n]
    assert sum(sizes) == len(words)

    def ranges(lengths):
        pos = 0
        out = []
        for n in lengths:
            out.append(Node(words[pos].start(), words[pos + n - 1].end()))
            pos += n
        assert pos == len(words)
        return out

    def shifted(lengths):
        pivot = len(lengths) // 2
        return ranges(lengths[pivot:] + lengths[:pivot])

    paragraphs = ranges(sizes)
    grouped = []
    first = 0
    nwords = 0
    for n, p in zip(sizes, paragraphs, strict=True):
        if nwords and tokens(src.text[first : p.hi]) > 190:
            grouped.append(nwords)
            nwords = 0
        if not nwords:
            first = p.lo
        nwords += n
    if nwords:
        grouped.append(nwords)
    q, r = divmod(len(words), len(sizes))
    uniform = [q + (i < r) for i in range(len(sizes))]
    out = dict(
        paragraph=paragraphs,
        shifted=shifted(sizes),
        uniform=ranges(uniform),
        bundle=ranges(grouped),
        bundleShifted=shifted(grouped),
        flat85=src.windows(85, 8),
        flat190=src.windows(190, 19),
        flat425=src.windows(425, 42),
    )
    for a, b in (("paragraph", "shifted"), ("bundle", "bundleShifted")):

        def size(c):
            return sorted(len(re.findall(r"\S+", src.text[n.lo : n.hi])) for n in out[c])

        assert size(a) == size(b)
    assert len(out["paragraph"]) == len(out["uniform"])
    return out


def boundary_overlap(nodes, other):
    a = {n.hi for n in nodes[:-1]}
    b = {n.hi for n in other[:-1]}
    return len(a & b), len(a)
