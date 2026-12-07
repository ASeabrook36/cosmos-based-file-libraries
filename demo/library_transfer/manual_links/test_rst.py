from .reader import has_role, visible_ranges
from .rst import Manual


def test_source_bound_sphinx_links_ignore_ambiguous_and_incomplete_mentions(tmp_path):
    (tmp_path / "qa").mkdir()
    (tmp_path / "guide").mkdir()
    origin = tmp_path / "qa/faq.txt"
    origin.write_text(
        "What do I open?\n===============\nSee :doc:`the original\n"
        " <../guide/first>` or :ref:`specific`.\nSee :ref:`reused` and :doc:`missing`.\n"
        ".. _reused:\n"
    )
    (tmp_path / "guide/first.txt").write_text(
        "Manual\n======\nThe general guidance goes here.\n\n.. _specific:\n\n"
        "Exception\n---------\nThe original exceptional case is documented here.\n"
        "\n.. _reused:\n\nAnother entry\n-------------\nSome unrelated source goes here.\n"
    )
    manual = Manual(tmp_path)
    found = manual.edges["qa/faq.txt"]
    assert len(found) == 2 and {f.role for f in found} == {"doc", "ref"}
    doc, ref = found
    assert (doc.start, doc.end, doc.target) == (3, 4, "guide/first.txt") and ref.lead == (9,)
    sources = [
        {"document": doc.source, "start_line": n, "start_char": 0, "end_char": len(manual.lines[doc.source][n - 1])}
        for n in (3, 4)
    ]
    assert not has_role(manual, visible_ranges({"sources": sources[:1]}), doc)
    assert has_role(manual, visible_ranges({"sources": sources}), doc)
    assert not has_role(
        manual, visible_ranges({"sources": [{**sources[0], "start_char": doc.begin_col + 1}, sources[1]]}), doc
    )
