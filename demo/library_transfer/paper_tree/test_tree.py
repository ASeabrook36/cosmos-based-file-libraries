from itertools import pairwise

from demo.library_transfer.reader.engine import tokens

from .nodes import Node, Source, sections, shuffled
from .pack import Packet, direct, tree


def test_actual_and_counterfeit_keep_same_tree_mass_at_all_levels():
    source = Source("# Paper\n## A\nBody\n## A ::: X\nLonger body.\n## A ::: Y\nOther.\n## B\nDone.")
    blocks, real = sections(source)
    fakeblocks, fake = shuffled(blocks)
    def leafsizes(xs):
        return sorted((x.depth, x.hi - x.lo) for x in xs)
    assert leafsizes(real) == leafsizes(fake)
    assert leafsizes(blocks) == leafsizes(fakeblocks)
    assert sorted((x.lo, x.hi) for x in real) != sorted((x.lo, x.hi) for x in fake)
    assert any(n.path == ("A",) and source.text[n.lo : n.hi].endswith("Other.\n") for n in real)
    assert all(a.hi == b.lo for a, b in pairwise(fakeblocks))


def test_strict_skips_oversize_but_anchored_crop_preserves_original_unicode_and_cap():
    source = Source("start " * 800 + "café 明日🙂 " * 60 + "ending " * 1000)
    parent = [Node(0, len(source.text))]
    leaf = [Node(4800, 5280)]
    assert not direct(source, "paper.md", 70, parent, [0], leaf, True).spans
    q = direct(source, "paper.md", 70, parent, [0], leaf, False)
    assert q.trace[0]["kind"] == "anchored excerpt"
    assert q.used == tokens("\n\n".join(q.parts)) <= 70
    assert any("café" in c for c in q.parts)


def test_hierarchy_picks_largest_complete_enclosing_parent_and_falls_back_to_leaf():
    src = Source("word " * 1500)
    anchor = Node(1000, 1100)
    parents = [Node(0, 7000), Node(800, 1500)]
    result = tree(src, "X", 300, [anchor], parents)
    assert result.trace[0]["node"] == [800, 1500] and result.trace[0]["kind"] == "whole"
    large = tree(src, "X", 2000, [anchor], parents)
    assert large.trace[0]["node"] == [0, 7000]
    assert Packet(src, "X", 300).card(800, 1500).endswith(src.text[800:1500])
