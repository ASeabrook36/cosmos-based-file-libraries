import numpy as np

from . import score, search


def small_reader():
    s = object.__new__(search.Search)
    s.docs = [
        dict(id="A", company="Arbor", period="2022", kind="10k", gitBlob="a"),
        dict(id="B", company="Arbor", period="2023", kind="10k", gitBlob="b"),
    ]
    s.coords = np.array([[0, 0, 0, 16], [0, 0, 8, 25], [1, 0, 0, 17]])
    s.page_view = {
        (0, 0): dict(title="Arbor 2022 p1", text="One two three four five x"),
        (1, 0): dict(title="Arbor 2023 p1", text="Inside next file."),
    }
    return s


def test_neighbor_preserves_file_and_packet_replay():
    s = small_reader()
    scores = np.array([0.1, 0.3, 0.9])
    # One seed at the file boundary. Higher-scoring adjacent index belongs to another filing.
    view = s.pack([1], scores, True)
    visible, text = score.unpack(view, s.page_view, s.docs)
    assert set(visible) == {("a", 0)}
    assert text.count("Arbor 2022 p1") == 2
    assert "Inside next" not in text
    view["top"] = [0, 0]
    result = score.evaluate(view, [(("a", 0), "five"), (("b", 0), "Inside")], s)
    assert result["firstFile"] and not result["allPages"]
    assert result["pageRecall"] == 0.5 and not result["allFiles"]


def test_packing_caps_addresses_before_scanning_the_whole_corpus(monkeypatch):
    s = small_reader()
    monkeypatch.setattr(search, "DEPTH", 1)
    view = s.pack([0, 2], None, False)
    visible, _ = score.unpack(view, s.page_view, s.docs)
    assert set(visible) == {("a", 0)}
