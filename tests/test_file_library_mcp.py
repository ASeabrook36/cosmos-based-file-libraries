from pathlib import Path

import pytest

from fli_demo.file_library_mcp import FileLibraryServer

ROOT = Path(__file__).resolve().parents[1] / "demo/source_context/libraries"


def test_search_parity_and_section_continuation(tmp_path):
    (tmp_path / "rules.md").write_text(
        "# Issuing tickets\n\n"
        + "\n".join(f"Line {i}. A long paragraph about the night ticket and missing stamps. " * 3 for i in range(80))
    )
    ordinary = FileLibraryServer(tmp_path, "search")
    adaptive = FileLibraryServer(tmp_path, "adaptive", max_calls=4)
    args = {"query": "missing stamps"}
    start = adaptive.call("search_passages", args)
    assert start == ordinary.call("search_passages", args)
    item = start["sources"][0]
    with pytest.raises(ValueError, match="outside"):
        adaptive.call("open_section", {"citation": "other.md:L1-L2"})
    page = adaptive.call("open_section", {"citation": item["citation"]})
    assert not page["complete_section"] and page["next_start_line"] == page["sources"][0]["end_line"] + 1
    follow = adaptive.call("open_section", {"citation": item["citation"], "start_line": page["next_start_line"]})
    assert follow["sources"][0]["start_line"] == page["next_start_line"]
    context = adaptive.call("inspect_context", {"citation": item["citation"]})
    assert context["sources"][0]["text"] == item["text"]
    with pytest.raises(ValueError, match="allowance"):
        adaptive.call("search_passages", args)


def test_auto_labels_and_on_demand_originals(tmp_path):
    text = "# Cabinet records\n\nEffective from 2030-04-02.\n\n## Bins\n\n| ID | Bin |\n| --- | --- |\n"
    text += "".join(f"| {i} | Cedar display {i} |\n" for i in range(150))
    (tmp_path / "cabinets.md").write_text(text.replace("Cedar display 139", "Cobalt night slot"))
    server = FileLibraryServer(tmp_path, "adaptive")
    packet = server.call("search_passages", {"query": "Cobalt night slot"})
    joined = "".join(row["text"] for row in packet["sources"])
    assert all(
        s in joined for s in ["Cobalt night slot", "# Cabinet records", "| ID | Bin |", "Effective from 2030-04-02"]
    )
    for r in packet["sources"]:
        assert r["text"] == "".join(
            text
            for text in (tmp_path / r["document"])
            .read_text()
            .splitlines(keepends=True)[r["start_line"] - 1 : r["end_line"]]
        )


def test_tool_inventory_follows_library():
    native = FileLibraryServer(ROOT / "zip-collisions/corpus")
    assert "lookup_rows" in native.tools and "convert_time" not in native.tools
    packet = native.call("lookup_rows", {"field": "ZIP", "value": "02554", "fiscal_year": 2026})
    assert packet["match"]["complete"] and len(packet["boundCells"]) == packet["match"]["matchedRows"] >= 2
    census = FileLibraryServer(ROOT / "census/corpus")
    assert "search_worksheet" in census.tools and "lookup_rows" not in census.tools
    cells = census.call("search_worksheet", {"query": "West Virginia"})
    assert any("columnPaths" in r for r in cells["sources"])
    with pytest.raises(ValueError, match="Unknown tool"):
        census.call("lookup_rows", {"field": "ZIP", "value": "02554"})
