import json

import pytest

from fli_demo.compact_table_citations_mcp import CompactRowServer
from fli_demo.table_evidence_lookup_mcp import TableEvidenceServer


@pytest.fixture
def corpus(tmp_path):
    p = tmp_path / "corpus"
    p.mkdir()
    (p / "a.md").write_text(
        "# West\n\n| Code | Mass (g) | Lot |\n| --- | --- | --- |\n"
        "| 001a | 20.0 | X |\n| 001A | 20 | X |\n| 001a | 19 | Y |\n\n"
        "## Another table\n\n| Lot | Code | Mass (kg) |\n| --- | --- | --- |\n| X | 001a | 3 |\n"
    )
    (p / "b.md").write_text(
        "# East\n\n| Mass (g) | Code |\n| --- | --- |\n| 40 | 001a |\n\n"
        "## Repeated columns\n\n| Code | Mass | Mass |\n| --- | --- | --- |\n| 001a | 2 | 3 |\n"
    )
    return p


def lookup(server, *pairs, **args):
    return server.call("lookup_table_rows", {"filters": [{"field": f, "values": v} for f, v in pairs], **args})


def test_public_tool_row_header_and_binding(corpus):
    s = TableEvidenceServer(corpus)
    before = CompactRowServer(corpus)
    assert s.call("search_passages", {"query": "West"}) == before.call("search_passages", {"query": "West"})
    s.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
        }
    )
    s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    tools = s.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert [t["name"] for t in tools].count("lookup_table_rows") == 1
    args = {"filters": [{"field": "code", "values": ["001a"]}]}
    out = s.handle(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "lookup_table_rows", "arguments": args}}
    )["result"]
    data, visible = out["structuredContent"], json.loads(out["content"][0]["text"])
    m = data["match"]
    assert m["recognizedTables"] == 4 and m["eligibleTables"] == m["tablesWithAllFields"] == 3
    assert m["complete"] and m["matchedRows"] == 4
    assert [r["headerLine"] for r in m["rows"]] == [3, 3, 11, 3]
    for r in m["rows"]:
        alias = data["rowCitations"][r["document"]][str(r["rowLine"])]
        original = s.call("open_row_citation", {"citation": alias, "binding": s.bind_answer(f"[{alias}]")})["sources"]
        assert all(v in data["sources"] for v in original)
        assert [v["start_line"] for v in original] == [r["headerLine"], r["rowLine"]]
        assert any(src["text"].startswith(f"[{alias}] ") for src in visible["sources"])
    assert visible["match"] == m


def test_conjunction_alternatives_and_absence_scope(corpus):
    s = TableEvidenceServer(corpus)
    r = lookup(s, ("Code", ["001A", "001a"]), ("Mass (g)", ["20.0"]), document="a.md")
    assert r["match"]["rows"] == [{"document": "a.md", "headerLine": 3, "rowLine": 5}]
    mixed = lookup(s, ("Code", ["001a"]), ("Lot", ["X"]), document="a.md", header_line=11)
    assert mixed["match"]["rows"] == [{"document": "a.md", "headerLine": 11, "rowLine": 13}]
    for value in ["1a", "001a ", "001 a"]:
        absent = lookup(s, ("Code", [value]))
        assert absent["match"]["status"] == "no_matches" and absent["match"]["matchedRows"] == 0
        assert absent["match"]["complete"]
    for pairs, args, status in [
        ([("Field", ["X"])], {}, "unknown_field"),
        ([("Mass (kg)", ["3"]), ("Mass (g)", ["20"])], {}, "no_common_table"),
        ([("Code", ["X"])], {"document": "other.md"}, "unknown_document"),
        ([("Code", ["X"])], {"document": "a.md", "header_line": 4}, "unknown_table"),
        ([("Code", ["X"])], {"document": "b.md", "header_line": 9}, "no_eligible_tables"),
    ]:
        result = lookup(s, *pairs, **args)["match"]
        assert result["status"] == status and result["matchedRows"] is None and not result["complete"]


def test_receipted_pagination_and_source_byte_limit(corpus, monkeypatch):
    monkeypatch.setattr("fli_demo.table_evidence_lookup_mcp.MAX_SOURCE_BYTES", 3000)
    (corpus / "c.md").write_text(
        "# Stock\n\n| Code | Item |\n| --- | --- |\n"
        + "| A | "
        + "q" * 3005
        + " |\n"
        + "".join(f"| A | Part {i} |\n" for i in range(11))
    )
    s = TableEvidenceServer(corpus)

    def page(**kw):
        return lookup(s, ("Code", ["A"]), document="c.md", **kw)["match"]

    first = page()
    assert first["matchedRows"] == 12 and first["oversizedRowsSkipped"] == 1 and not first["complete"]
    assert first["includedRows"] == 7 and first["nextOffset"] == 8
    with pytest.raises(ValueError, match="Continuation"):
        page(offset=8)
    n = page(offset=8, expected_result=first["resultId"])
    assert n["includedRows"] == 4 and n["nextOffset"] is None and not n["complete"]
    assert {v["rowLine"] for v in [*first["rows"], *n["rows"]]} == set(range(6, 17))
    with pytest.raises(ValueError, match="Continuation"):
        lookup(s, ("Code", ["001a"]), offset=1, expected_result=first["resultId"])


def test_bounds_and_budget(corpus):
    s = TableEvidenceServer(corpus, max_calls=1)
    for args in [
        {"filters": []},
        {"filters": [{"field": "Code", "values": [1]}]},
        {"filters": [{"field": "Code", "values": ["A"]}], "header_line": 2},
        {"filters": [{"field": "Code", "values": ["A"] * 9}]},
        {"filters": [{"field": "Code", "values": ["A"]}], "offset": True},
        {"filters": [{"field": "Code", "values": ["A"]}, {"field": "code", "values": ["B"]}]},
    ]:
        with pytest.raises(ValueError):
            s.call("lookup_table_rows", args)
    lookup(s, ("Code", ["001a"]))
    with pytest.raises(ValueError, match="allowance"):
        lookup(s, ("Code", ["001a"]))
