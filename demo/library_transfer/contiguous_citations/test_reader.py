from .reader import joined


def test_neighbor_hits_rejoin_in_physical_order():
    docs = [{"title": "A", "text": "abcdefghij"}]
    spans = [[[0, 4, 6]], [[0, 9, 10]], [[0, 1, 4]]]
    out, original, result = joined(docs, spans)
    assert out == [[[0, 1, 6]], [[0, 9, 10]]]
    assert original != result and "bcdef" in result


def test_multi_range_block_never_silently_claims_a_gap():
    docs = [{"title": "A", "text": "abcdefghij"}]
    blocks = [[[0, 1, 3], [0, 8, 10]], [[0, 3, 5]]]
    out, original, result = joined(docs, blocks)
    assert out == blocks and original == result


def test_separate_files_are_distinct_even_at_identical_offsets():
    docs = [{"title": "A", "text": "aaa"}, {"title": "B", "text": "bbb"}]
    blocks = [[[0, 0, 1]], [[1, 1, 3]]]
    assert joined(docs, blocks)[0] == blocks
