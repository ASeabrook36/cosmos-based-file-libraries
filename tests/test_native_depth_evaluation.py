import importlib
import json
from pathlib import Path

from fli_demo.file_library_mcp import FileLibraryServer
from fli_demo.section_discovery import load_sections


def test_native_depth_counts_source_acquisition_and_complete_section(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "demo/section_discovery/evaluation"))
    depth = importlib.import_module("run_native_depth")
    (tmp_path / "desk.md").write_text(
        "# Receipt book\n\n## Changes\n\nPlant Indigo tickets in the red tray.\n"
        + "\n".join(f"Line {i} has the ordinary desk's date." for i in range(28))
        + "\n"
    )
    q = "What is the red tray used for?"
    server = FileLibraryServer(tmp_path, "adaptive", 4)
    requests = [("search_passages", {"query": q})]
    calls = []

    def apply(name, arguments):
        p = server.call(name, arguments)
        calls.append(
            {
                "tool": name,
                "arguments": arguments,
                "status": "completed",
                "error": None,
                "result": {"content": [{"type": "text", "text": json.dumps(p)}], "structured_content": p},
            }
        )
        return p

    packet = apply(*requests[0])
    ref = next(r for r in packet["sources"] if r["start_line"] >= 3)
    apply("open_section", {"citation": ref["citation"]})
    sections = {s.reference: s for s in load_sections(tmp_path)}
    case = {"claims": [{"id": "G", "fact": "red tray", "evidence": [{"file": "desk.md", "start": 5, "end": 5}]}]}
    raw, actions = depth.inspect_calls(
        FileLibraryServer(tmp_path, "adaptive", 4),
        {"calls": calls, "answer": "Return the ticket [desk.md:L3–L5]."},
        case,
        tmp_path,
        sections,
    )
    assert raw and actions[0]["newlyCompleteListedFacts"] == ["G"]
    assert actions[1]["anchoredSection"]["deliveredWholeAuthoredSection"]
    assert depth.depth_choice({a["tool"] for a in actions}) == "section"
    assert all(
        x in depth.code_closure()
        for x in [
            "src/fli_demo/file_library_mcp.py",
            "scripts/ask_file_library.py",
            "src/fli_demo/publisher_metadata.py",
        ]
    )
