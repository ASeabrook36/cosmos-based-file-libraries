from demo.library_transfer.paper_overviews.freeze import annotation
from demo.library_transfer.paper_overviews.score import evaluate, ranges


def test_partial_highlight_coverage_fails_without_filling_a_missing_word():
    lines = ["The three steps are gather, compare, and verify.", "Exception for retired files."]
    originals = {
        "evidence": lines,
        "highlighted_evidence": lines,
        "extractive_spans": ["gather", "verify"],
        "free_form_answer": None,
        "unanswerable": False,
        "yes_no": None,
    }
    key = annotation({"annotation_id": "source", "answer": originals}, lines, {s: [i] for i, s in enumerate(lines, 1)})
    pieces = [(1, 0, 26), (1, 36, len(lines[0])), (2, 0, len(lines[1]))]
    sources = [dict(start_line=n, end_line=n, start_char=a, end_char=b, text=lines[n - 1][a:b]) for n, a, b in pieces]
    scores = evaluate([key], ranges({"sources": sources}, lines), lines)
    assert scores["highlights"] is False and scores["exactAnswers"] is True


def test_figure_only_proof_or_missing_paragraph_highlight_remains_unknown():
    def labels(paras, highlights):
        data = dict(
            evidence=paras,
            highlighted_evidence=highlights,
            extractive_spans=[],
            free_form_answer="report",
            unanswerable=False,
            yes_no=None,
        )
        return annotation(
            dict(annotation_id="abc", answer=data), ["A paper", "B paper"], {"A paper": [1], "B paper": [2]}
        )

    assert not any(labels(["FLOAT SELECTED: Figure 1"], [])["eligible"].values())
    key = labels(["A paper", "B paper"], ["A paper"])["eligible"]
    assert key["paragraphs"] and not key["highlights"]


def test_publisher_highlight_crosses_heading_and_multiple_source_lines():
    from demo.library_transfer.paper_overviews.expanded_report import check_highlight
    from demo.library_transfer.paper_overviews.source_repair import literal, searchable

    lines = ["## Findings", "Rain fell.", "Snow followed."]
    joined, offsets = searchable(lines)
    chains = literal("Findings Rain fell. Snow", joined, offsets, {1, 2, 3})
    assert chains == [[[1, 3, 11], [2, 0, 10], [3, 0, 4]]]
    assert literal("Findings Rain fell. Snow", joined, offsets, {1, 3}) == []
    anns = [{"eligible": {"highlights": True}, "chains": [chains]}]
    assert check_highlight(anns, {1: [(3, 11)], 2: [(0, 10)], 3: [(0, 4)]})
    assert not check_highlight(anns, {1: [(3, 11)], 2: [(0, 10)], 3: [(0, 3)]})
