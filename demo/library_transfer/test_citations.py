import hashlib
from types import SimpleNamespace

import pytest

from demo.library_transfer.citations import TableCitations


def test_explicit_header_and_row_share_one_revision_bound_citation():
    lines = ["| Region | 2023 | 2024 |", "|---|---:|---:|", "| North | 8 | 11 |", "", "| no | clear | header |"]
    digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    engine = SimpleNamespace(lines={"data.md": lines}, digests={"data.md": digest})
    c = TableCitations(engine)
    offered = c.available([{"document": "data.md", "start_line": 3, "end_line": 5}])
    assert len(offered) == 1
    handle = offered[0]["citation"]
    packet = c.open(handle)
    assert [s["start_line"] for s in packet["sources"]] == [1, 3]
    assert all(s["source_sha256"] == digest for s in packet["sources"])
    assert "2024" in packet["text"] and "11" in packet["text"]
    with pytest.raises(ValueError, match="Unknown"):
        c.open("bad")
    engine.digests["data.md"] = "1" * 64
    with pytest.raises(ValueError, match="Unknown"):
        TableCitations(engine).open(handle)
