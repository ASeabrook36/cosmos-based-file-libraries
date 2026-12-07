from .exposure import covers, packet_ranges


def test_exact_offsets_preserve_real_gaps_and_repeated_text():
    line = "alpha beta alpha beta"
    doc = "one.md"
    docs = {doc: ([line], "sha")}

    def span(a, b):
        return dict(document=doc, start_line=1, end_line=1, start_char=a, end_char=b, text=line[a:b])

    packet = dict(text="alpha / beta", sources=[span(0, 5), span(6, 10)])
    ranges = packet_ranges(packet, docs)
    assert covers(span(0, 10), ranges)
    assert not covers(span(11, 21), ranges)
    packet = dict(text="alpha / alpha", sources=[span(0, 5), span(11, 16)])
    assert not covers(span(0, 16), packet_ranges(packet, docs))
