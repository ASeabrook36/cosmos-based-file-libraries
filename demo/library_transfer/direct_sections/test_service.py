
import numpy as np
import pytest

from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.scoped.reader import ScopedLibrary

from .service import OPEN, SEARCH, SectionServer


class Encoder:
    def encode(self, texts, *, cache=True):
        return np.ones((len(texts), 8), dtype="float32")


def test_direct_source_search_and_bounded_open(tmp_path):
    p = tmp_path / "procedures.md"
    s = (
        "# Handbook\n## Appeals\n"
        + ("The appeals department receives forms. " * 50)
        + "\n### Deadline\nAn appeal must arrive within 17 days.\n## Refunds\nSales receipts are required."
    )
    p.write_text(s)
    lib = ScopedLibrary(tmp_path, Encoder(), {})
    server = SectionServer(lib, tmp_path)
    try:
        view = server.call(
            SEARCH, {"document": p.name, "query": "appeals department receives forms", "max_tokens": 100}
        )
        assert "appeals department" in view["evidence"] and tokens(view["evidence"]) == view["evidenceTokens"] <= 100
        idx = server.section_indexes[p.name]
        branch = next(
            n
            for n in idx.by_ref.values()
            if n.node.path == ("Handbook", "Appeals") and "within 17 days" in idx.source.text[n.node.lo : n.node.hi]
        )
        read = {"section_id": branch.ref, "document": p.name, "revision": view["revision"], "max_tokens": 64}
        cursor = 0
        parts = []
        while cursor is not None:
            v = server.call(OPEN, {**read, "cursor": cursor})
            parts.append(v["evidence"].split("\n", 1)[1])
            cursor = v["nextCursor"]
            assert v["evidenceTokens"] <= 64
        assert "".join(parts) == s[branch.node.lo : branch.node.hi]
        with pytest.raises(ValueError):
            server.call(SEARCH, {"document": "../procedures.md", "query": "anything"})
        with pytest.raises(ValueError):
            server.call(OPEN, {**read, "revision": "wrong"})
        p.write_text(s + "\nRevised.")
        with pytest.raises(ValueError):
            server.call(OPEN, read)
        with pytest.raises(ValueError):
            server.call(SEARCH, {"query": "deadline", "document": p.name})
    finally:
        server.close()
        lib.close()
