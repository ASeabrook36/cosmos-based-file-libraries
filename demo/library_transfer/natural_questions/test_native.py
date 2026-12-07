from collections import defaultdict

import pytest

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import native


def test_gate_and_directional_ties():
    assert native.choose({"promoted": []}) == {"promoted": False}
    groups = {k: {} for k in ("A", "B", "all")}
    contrasts = defaultdict(dict)
    promoted = []
    for scope, cap, kind, a, b in [
        ("supplied", 900, "sections", 30, 30),
        ("selected", 900, "blocks", 45, 45),
        ("library", 5500, "sections", 50, 50),
        ("library", 900, "sections", 25, 30),
        ("library", 900, "blocks", 28, 28),
    ]:
        k = f"{scope}/{kind}/{cap}"
        promoted.append(k)
        for p, v in (("A", a), ("B", b)):
            groups[p][k] = dict(long=[v, 56])
            contrasts[k][p] = dict(bestLong=20, supportsPromotion=True)
    for scope in native.SCOPES:
        for cap in (900, 5500):
            for name, a, b, c in (("fine", 21, 32, 890), ("fixed500", 22, 33, 898), ("fixed5000", 22, 33, 885)):
                groups["all"][f"{scope}/{name}/{cap}"] = dict(long=[a, 112], short=[b, 96], meanTokens=c)
    out = native.choose(dict(promoted=promoted, panels=groups, contrasts=contrasts))
    assert (out["scope"], out["cap"], out["arms"]) == (
        "library",
        900,
        ["blocks", "shiftedBlocks", "fixed5000", "nearby"],
    )
    groups["A"]["library/sections/900"]["long"] = [28, 56]
    assert native.choose(dict(promoted=promoted, panels=groups, contrasts=contrasts))["method"] == "sections"


def test_multi_document_original_cards_and_hash_failure():
    data = {"one.md": "α entry\nsecond row", "two.md": "Old heading\nNew rule starts\nLast row"}
    sources = {d: (Source(s), native.prepare.h(s), s.splitlines()) for d, s in data.items()}
    intervals = [("two.md", 2, 16), ("one.md", 1, 11), ("two.md", 22, len(data["two.md"]))]
    text = "\n\n".join(Packet(sources[d][0], d, 100).card(a, b) for d, a, b in intervals)
    view = dict(ranges=intervals, tokens=tokens(text), visibleSHA256=native.prepare.h(text))
    r = native.packet(view, sources, 100)
    study.check_sources(r, {d: (v[1], v[2]) for d, v in sources.items()}, 100)
    assert r["text"] == text and r["sources"][0]["text"] == "d heading"
    assert len({s["document"] for s in r["sources"]}) == 2
    with pytest.raises(AssertionError):
        native.packet({**view, "visibleSHA256": "a" * 64}, sources, 100)


def test_true_null_and_alternatives_are_separate():
    q = dict(
        id="q",
        question="Who and what?",
        category="short",
        yesNo=False,
        targets=[["Smith", "Institute"], ["Smyth", "Institute"]],
    )
    d = native.rubric(q)
    assert d["question"] == q["question"] and '"Smith", "Institute"' in d["answer"]
    assert "Smyth" in d["answer"] and "together" in d["facts"][0]["text"]
    z = native.rubric({**q, "targets": [], "long": [], "short": [], "category": "null"})
    assert "intentionally unanswerable" in z["facts"][0]["text"] and "another document" in z["facts"][0]["text"]
