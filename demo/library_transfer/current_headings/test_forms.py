from demo.library_transfer.current_baseline.engine import NativeChunk, Piece
from demo.library_transfer.current_headings.build import forms


def test_only_the_carried_prefix_is_removed_or_rotated():
    def chunk(i, heading, body, line):
        text = (heading + "\n" if heading else "") + body
        parts = [Piece(0, len(heading), line, 3)] if heading else []
        return NativeChunk("paper.md", i, text, heading, "test", parts)

    inputs = [
        chunk(0, "First", "First still occurs in the original body.", 1),
        chunk(1, "First", "More material.", 1),
        chunk(2, "Second", "Another section.", 7),
        chunk(3, None, "No heading here.", 9),
    ]
    labelled = ["paper.md | Demo\n" + c.text for c in inputs]
    representations, reach = forms(inputs, labelled)
    assert representations["actual"] == labelled
    assert representations["fileTitleBody"][0] == "paper.md | Demo\nFirst still occurs in the original body."
    assert representations["rotatedHeading"][0].startswith("paper.md | Demo\nSecond\nFirst")
    assert representations["fileTitleOnly"] == ["paper.md | Demo"] * 4
    assert representations["rotatedHeading"][-1] == labelled[-1]
    assert reach["repeatedSourceHeading"] == 1


def test_one_heading_has_no_true_rotated_negative():
    c = NativeChunk("file.md", 0, "Title\ncontent", "Title", "test", [Piece(0, 5, 1, 2)])
    representations, reach = forms([c], ["file.md | Title\n" + c.text])
    assert representations["rotatedHeading"] == representations["actual"]
    assert reach["rotatedChanged"] == 0 and reach["nonTitleHeading"] == 0
