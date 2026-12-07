from fli_demo.local_retrieval_mcp import RetrievalServer
from fli_demo.source_view import expand
from scripts.ask_section_library import citation_check


def reply(doc, first, last, revision="abc"):
    rows = [{"document": doc, "source_sha256": revision, "start_line": first, "end_line": last}]
    return {"status": "completed", "result": {"structured_content": {"sources": rows}}}


def test_native_citations_cover_adjacent_excerpts_and_named_files():
    calls = [reply("Rate table.md", 3, 4), reply("Rate table.md", 2, 3), reply("Rate table.md", 5, 8)]
    assert citation_check("As printed [Rate table.md:L2-L7].", calls) is None
    assert "Unverified" in citation_check("Unseen [Rate table.md:L1-L7].", calls)
    assert "Unverified" in citation_check("Unseen [Rate table.md:L8-L3].", calls)
    assert "Unverified" in citation_check("Unseen [wrong.md:L3].", calls)
    assert "Unverified" in citation_check("[Rate table.md:L2–L7]", calls[1:])
    assert "Multiple source revisions" in citation_check(
        "See [Rate table.md:L3].", [*calls, reply("Rate table.md", 3, 5, "def")]
    )


def test_native_budget_enforced_and_compact_result_fully_citable(tmp_path):
    import pytest

    (tmp_path / "notes.md").write_text("# Source revision\n\nA cobbler owns two ships.\n")
    srv = RetrievalServer(tmp_path, "context", "compact", 1)
    result = srv.call("search_passages", {"query": "cobbler"})
    full = expand(result)
    assert full["sources"][0]["text"].endswith("two ships.\n")
    with pytest.raises(ValueError, match="allowance"):
        srv.call("search_passages", {"query": "cobbler"})
