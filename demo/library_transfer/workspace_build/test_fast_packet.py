import random

from demo.library_transfer.claim_evidence.reader import Packet, Span
from demo.library_transfer.reader.engine import tokens

from .fast_packet import FastPacket


def test_prefix_split_and_trim_reproduce_original():
    rng = random.Random(3382)
    symbols = "Aé风!9  \t\n.[]'s🙂"
    docs = [
        dict(title=n, text="".join(rng.choice(symbols) for _ in range(185)))
        for n in ("foo.csv", "odd.!", "数😀", "foo5", "")
    ]
    for cap in (12, 35, 90, 170, 370):
        expected, actual = Packet(docs), FastPacket(docs)
        for i in range(28):
            d = rng.randrange(len(docs))
            a, b = sorted(rng.sample(range(185), 2))
            span = [Span(d, a, b)]
            trim = bool(i % 2)
            assert expected.add(span, cap, trim=trim) == actual.add(span, cap, trim=trim)
            assert expected.parts == actual.parts and expected.blocks == actual.blocks
            assert expected.used == actual.used == tokens("\n\n".join(actual.parts))
