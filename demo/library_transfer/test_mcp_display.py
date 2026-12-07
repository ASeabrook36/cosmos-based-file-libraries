import pytest

from demo.library_transfer.mcp_display import AgentView, normalize


def test_host_resolves_each_offered_row_and_revision_to_the_original_across_messages():
    host = AgentView()
    documents = [{"document": name, "revision": name * 12} for name in ("North", "South")]
    rows = [
        {"document": "North", "citation": "original-a", "headerLine": 2, "headerLines": [2, 3], "rowLine": 9},
        {"document": "South", "citation": "original-b", "headerLine": 2, "rowLine": 9},
    ]
    first = {"evidence": "Both original rows.", "documents": documents, "tableCitations": rows}
    second = {"evidence": "Southern row.", "documents": documents[1:], "tableCitations": rows[1:]}
    initial = host.render(first)
    later = host.render(second)
    assert normalize(host.expand(initial)) == normalize(first)
    assert normalize(host.expand(later)) == normalize(second)
    assert initial["documents"][1] == later["documents"][0]
    alias = later["documents"][0]["tables"]["2"]["9"]
    assert host.arguments("open_table_citation", {"citation": alias}) == {"citation": "original-b"}
    with pytest.raises(ValueError, match="different file"):
        host.arguments("read_section", {"revision": later["documents"][0]["revision"], "document": "North"})
