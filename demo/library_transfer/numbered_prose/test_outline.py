from .outline import detect, printed


def test_a_verified_series_preserves_original_contents_and_length_control():
    for numbered in (
        ["1. Alpha", "2. Beta", "3. Gamma", "4. Delta"],
        ["Article I", "Article II", "Article III", "Article IV"],
    ):
        text = "Preamble\n" + "\n".join(s + "\nSome original terms." for s in numbered)
        true, shifted, lines = detect(text)
        assert len(true) == len(shifted) == len(lines) == 5
        assert "".join(text[z.lo : z.hi] for z in true) == text
        assert [text[z.lo :].splitlines()[0] for z in true[1:]] == numbered


def test_rejects_false_prose_splits_and_local_lists():
    assert printed("1.25 times the original amount") is None
    assert printed("I work in the office.") is None
    assert printed("12/2025 in Boston") is None
    assert not detect("Terms\n1. One\n2. Two\n4. Four\n5. Five")[0]
    assert not detect("Long prior story. " * 80 + "\n1. Tea\n2. Coffee\n3. Soda\n4. Water")[0]
