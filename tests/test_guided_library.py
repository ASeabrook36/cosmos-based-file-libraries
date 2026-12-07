import json
from pathlib import Path

from fli_demo.file_library_mcp import FileLibraryServer
from fli_demo.guided_library_mcp import GuidedLibraryServer

LIB = Path(__file__).resolve().parents[1] / "demo/source_context/libraries"


def lines(packet):
    return {(s["document"], n) for s in packet["sources"] for n in range(s["start_line"], s["end_line"] + 1)}


def test_each_suggested_action_resolves_previously_unseen_original_lines():
    cases = json.loads((LIB / "confirm/evaluation/questions.json").read_bytes())
    question = next(q["question"] for q in cases if q["id"] == "H02")
    source = LIB / "confirm/corpus"
    guided = GuidedLibraryServer(source, "guided", 4)
    ordinary = FileLibraryServer(source, "adaptive", 4)
    args = {"query": question}
    result = guided.call("search_passages", args)
    hints = result.pop("nextReads")
    assert result == ordinary.call("search_passages", args)
    assert guided.tool_list() == ordinary.tool_list()
    assert 1 <= len(hints) <= 2
    seen = lines(result)
    for h in hints:
        assert h["tool"] in ("inspect_context", "open_section")
        assert set(h) <= {"available", "tool", "arguments", "unseenLines", "unseenNonblankLines"}
        assert h["arguments"]["citation"] in {s["citation"] for s in result["sources"]}
        following = guided.call(h["tool"], h["arguments"])
        assert lines(following) - seen
        if h["tool"] == "inspect_context":
            assert len(lines(following) - seen) == h["unseenLines"]


def test_no_offer_when_every_original_line_already_delivered(tmp_path):
    (tmp_path / "note.md").write_text("# Desk\nCobalt folders are on the shelf.\n")
    reader = GuidedLibraryServer(tmp_path, "guided", 4)
    assert "nextReads" not in reader.call("search_passages", {"query": "Cobalt"})


def test_no_unusable_hint_after_budget_is_spent():
    reader = GuidedLibraryServer(LIB / "confirm/corpus", "guided", 1)
    assert "nextReads" not in reader.call("search_passages", {"query": "edition"})
