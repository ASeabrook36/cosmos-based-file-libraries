from demo.library_transfer.paper_paragraphs.block_rule import route
from demo.library_transfer.paper_paragraphs.score import complete, locations, witness
from demo.library_transfer.paper_tree.nodes import Source


def test_exact_answer_cannot_match_fragments_or_citation_labels():
    text = "The systems used A4 and 14. Another group used 4  samples."
    assert locations(text, "4") == [(47, 48)]
    assert locations(text, "4 samples") == [(47, 57)]
    assert locations(text, "the") == []


def test_components_of_alternative_human_answers_stay_together():
    src = Source("red or green. blue or yellow.")
    annotations = [
        {"target": spans, "extractive": spans, "eligible": {"highlights": False}}
        for spans in (["red", "blue"], ["green", "yellow"])
    ]
    keys = witness(annotations, src)
    assert complete(keys["literal"], [(0, 3), (14, 18)])
    assert complete(keys["literalMulti"], [(7, 12), (22, 28)])
    assert not complete(keys["literal"], [(0, 3), (22, 28)])
    assert complete([], [(0, 29)]) is None


def test_file_route_uses_nonempty_block_median_and_inclusive_paragraph_cutoffs():
    assert route(["", "  ", " x" * 47]) == ("flat190", 47)
    assert route([" x" * 47, " x" * 48]) == ("paragraph", 47.5)
    assert route([" x" * 380]) == ("paragraph", 380)
    assert route([" x" * 381]) == ("near190", 381)
    assert route([" ", ""]) == ("flat190", None)
