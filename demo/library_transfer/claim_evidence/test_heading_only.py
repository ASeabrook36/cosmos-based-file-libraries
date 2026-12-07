from demo.library_transfer.claim_evidence import heading_only, reader
from demo.library_transfer.reader.engine import tokens


def source():
    return {
        "title": "Quarterly review",
        "order": ["sentence_0", "section_0", "section_1", "sentence_1", "section_2", "sentence_2"],
        "sentence_0": "A general introduction.",
        "section_0": {"value": "Financial year 2021", "level": 1},
        "section_1": {"value": "North region", "level": 2},
        "sentence_1": "The revenue total was 15 units.",
        "section_2": {"value": "South region", "level": 2},
        "sentence_2": "The revenue total was 18 units.",
    }


def span(index, name):
    e = index.pages[0]["elements"][name]
    return reader.Span(0, e["start"], e["end"])


def block(s):
    return [(s.doc, s.start, s.end)]


def test_path_includes_only_governing_ancestors_and_nearest_only_the_child():
    idx = heading_only.Headings([source()])
    region = span(idx, "sentence_2")
    assert idx.context([region], "path", []) == [span(idx, "section_0"), span(idx, "section_2")]
    assert idx.context([region], "nearest", []) == [span(idx, "section_2")]
    assert idx.context([span(idx, "sentence_0")], "path", []) == []
    starting_inside_heading = reader.Span(0, span(idx, "section_2").start + 1, region.end)
    assert idx.context([starting_inside_heading], "path", []) == [span(idx, "section_0")]


def test_correct_heading_preserved_once_across_deduplicated_passages():
    idx = heading_only.Headings([source()])
    result = heading_only.package(idx, [block(span(idx, "sentence_1")), block(span(idx, "sentence_2"))], 900, "path")
    text = "\n".join(result.parts)
    assert text.count("Financial year 2021") == text.count("South region") == text.count("North region") == 1
    assert "South region\nThe revenue total was 18 units" in text


def test_when_only_the_heading_would_fit_keeps_the_answer_passage():
    idx = heading_only.Headings([source()])
    body = span(idx, "sentence_2")
    cap = tokens("[S1] Quarterly review\nThe")
    result = heading_only.package(idx, [block(body)], cap, "path")
    assert result.used <= cap
    assert any(a == body.start and b > a for _, a, b in result.blocks[0])


def test_physical_prefix_respects_heading_budget_and_prior_reads():
    idx = heading_only.Headings([source()])
    s = span(idx, "sentence_2")
    formal = idx.context([s], "path", [])
    physical = idx.context([s], "preceding", [(0, s.start - 5)])
    assert len(physical) == 1 and s.start - 5 <= physical[0].start < physical[0].end == s.start
    text = idx.pages[0]["text"]
    assert tokens(text[physical[0].start : s.start]) <= tokens("\n".join(text[x.start : x.end] for x in formal))
