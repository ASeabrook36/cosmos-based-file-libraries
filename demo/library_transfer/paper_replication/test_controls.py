from itertools import pairwise

from demo.library_transfer.paper_replication.controls import shifted
from demo.library_transfer.paper_replication.selection import target
from demo.library_transfer.paper_tree.nodes import Source, sections


def test_paragraph_control_moves_boundaries_but_preserves_all_printed_paragraphs_and_counts():
    text = "# Paper\n## First\nAlpha.\nBeta.\nGamma.\n## Second\nDelta.\n## Third\nEpsilon.\nZeta."
    src = Source(text)
    nodes, _ = sections(src)
    controls, empty = shifted(src)
    other = controls["paragraphMatchedSection"]

    def body_counts(ns):
        return sorted(sum(not s.startswith("#") for s in text[n.lo : n.hi].splitlines()) for n in ns)

    assert empty == 0 and body_counts(nodes) == body_counts(other) == [1, 2, 3]
    assert [n.hi for n in nodes] != [n.hi for n in other]
    assert all(a.hi == b.lo for a, b in pairwise(other))
    assert "".join(text[n.lo : n.hi] for n in other) == text


def test_heading_only_unit_retains_row_count_and_original_unicode_source():
    src = Source("# P\n## One\n## Two\nCafé.\n## Two ::: Extra\n明日.\n最後.")
    controls, empty = shifted(src)
    true, _ = sections(src)
    assert empty == 1
    for units in controls.values():
        assert len(units) == len(true)
        assert "".join(src.text[x.lo : x.hi] for x in units) == src.text


def test_boolean_reference_is_kept_separate_from_abstention():
    common = {"free_form_answer": "", "extractive_spans": []}
    assert target({"answer": {**common, "yes_no": False, "unanswerable": False}}) == ["No"]
    assert target({"answer": {**common, "yes_no": None, "unanswerable": True}}) is None
