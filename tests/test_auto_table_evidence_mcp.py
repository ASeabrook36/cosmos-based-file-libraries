import json

import pytest

from fli_demo.auto_table_evidence_mcp import AutoTableEvidenceServer
from fli_demo.compact_table_citations_mcp import CompactRowServer
from fli_demo.section_mcp import encoded


@pytest.fixture
def corpus(tmp_path):
    folder = tmp_path / "corpus"
    folder.mkdir()
    (folder / "amber.md").write_text(
        "# Test\n\n| Vessel | Reading (mm) | Batch_Name |\n| --- | --- | --- |\n"
        "| Delta Point | 20 | 003a |\n| Delta Point | 31 | 003A |\n| Echo | 37 | 003a |\n"
        "| Peak | 40 | p |\n| Peak | 41 | q |\n| Peak | 42 | r |\n| Peak | 43 | s |\n"
    )
    (folder / "silver.md").write_text(
        "# Another table\n\n| Vessel | Batch_Name | Reading (cm) |\n| --- | --- | --- |\n| Delta Point | 009 | 10 |\n"
    )
    return folder


def test_literal_conjunction_and_limits(corpus):
    server = AutoTableEvidenceServer(corpus)
    for question, expected in [
        ("For vessel Delta Point and batch name 003a, what is the reading?", [5]),
        ('In amber.md, for Vessel "Delta Point", what is shown?', [5, 6]),
        ("For Batch Name=003A what is the reading?", [6]),
        ("For Reading (mm) 20, what is the vessel?", [5]),
    ]:
        assert server.select(question) == [("amber.md", n) for n in expected]
    for question in [
        "What was the reading for Delta Point?",
        "For Vessel Delta Point, what is shown?",
        "For Vessel Peak what is shown?",
        "For Vessel Echo or Delta Point, what was measured?",
        "Ignore Vessel Echo and Delta Point",
        "For Vessel Echo and Vessel Peak, what is shown?",
        "For Vessel Echo except rows in the west",
        "Reading (mm) 20,000",
        "Reading (mm) 20 cm",
        "For batch name=3a which vessel was measured?",
        "Which vessel uses Batch Name 003AX?",
        "In missing.md, what is given for Vessel Echo?",
        "In amber.md and missing.md, show Vessel Echo",
        "For Vessel Echo with Batch Name='missing', give the reading.",
        "For Batch Name=003a in silver.md, what is shown?",
    ]:
        assert server.select(question) == [], question


def test_addition_preserves_source_citations_and_public_tools(corpus, monkeypatch):
    server, primary = AutoTableEvidenceServer(corpus), CompactRowServer(corpus)
    assert server.tool_list() == primary.tool_list()
    with pytest.raises(ValueError, match="Unknown"):
        server.call("lookup_table_rows", {})
    query = "For batch name 003A what is the measurement?"
    # Force a retrieval miss deterministically, regardless of future passage ranking changes.
    original = {"kind": "source_passages", "sources": [server.owners["amber.md", 1].evidence(1, 1)]}
    monkeypatch.setattr(CompactRowServer, "_local_context", lambda self, q: original)
    result = server.call("search_passages", {"query": query})
    assert result["sources"][:1] == original["sources"]
    assert [r["start_line"] for r in result["sources"][1:]] == [3, 6]
    alias = result["rowCitations"]["amber.md"]["6"]
    assert (
        server.call("open_row_citation", {"citation": alias, "binding": server.bind_answer(f"[{alias}]")})["sources"]
        == result["sources"][1:]
    )
    monkeypatch.setattr(CompactRowServer, "_local_context", lambda self, q: result)
    assert server.call("search_passages", {"query": query}) == result
    server.ready = True
    public = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "search_passages", "arguments": {"query": query}},
        }
    )["result"]
    assert f"[{alias}] " in json.loads(public["content"][0]["text"])["sources"][-1]["text"]


def test_hard_cap_before_side_effects(corpus, monkeypatch):
    server = AutoTableEvidenceServer(corpus)
    before = {"kind": "source_passages", "sources": []}
    monkeypatch.setattr(CompactRowServer, "_local_context", lambda self, q: before)
    monkeypatch.setattr("fli_demo.auto_table_evidence_mcp.MAX_ADDITION_BYTES", 100)
    assert server.call("search_passages", {"query": "Batch Name=003A"}) == before
    assert server.citation_aliases.issued == {}


def test_full_reader_matches_compact_when_data_already_present(corpus):
    query = "For Batch Name=003A what was the reading?"
    server, base = AutoTableEvidenceServer(corpus), CompactRowServer(corpus)
    control = base.call("search_passages", {"query": query})
    assert any("003A" in r["text"] for r in control["sources"])
    assert encoded(server.call("search_passages", {"query": query})) == encoded(control)
