import numpy as np

from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader.engine import tokens


class ConstantEncoder:
    inferred = warm_hits = 0

    def encode(self, texts):
        return np.ones((len(texts), 4), dtype="float32")


def test_search_spans_and_rendering():
    text = (
        "# Operations\n## Accounts\n"
        + "ordinary ☘ sentence. " * 350
        + "\n### Appeals\n"
        + "appeal deadline. " * 800
        + "\n## Other\n"
        + "other. " * 2000
    )
    lib = reader.Library({"policy.md": text}, ConstantEncoder())
    try:
        doc = lib.docs["policy.md"]
        assert all(doc.text[c.lo : c.hi] for c in doc.children)
        h = next(c for c in doc.children if doc.text[c.lo : c.hi].startswith("### Appeals"))
        assert [doc.text[x.lo : x.hi].splitlines()[0] for x in doc.stack[h]] == [
            "### Appeals",
            "## Accounts",
            "# Operations",
        ]
        assert len(lib.units["direct5000"]) > 1
        views = lib.query("appeal deadline", np.ones(4))
        for (_arm, cap), view in views.items():
            spans = [reader.Span(*s) for s in view["ranges"]]
            assert tokens("\n\n".join(doc.card(s) for s in spans)) == view["tokens"] <= cap
            for a, b in zip(sorted(spans), sorted(spans)[1:], strict=False):
                assert a.hi <= b.lo
        assert "anchored-crop" in views["direct5000", 900]["choices"]
        assert "whole" in views["direct5000", 5500]["choices"]
        assert len(doc.text[h.lo : h.hi]) > 0
    finally:
        lib.close()
