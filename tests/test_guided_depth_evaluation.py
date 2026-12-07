import importlib
import json
from pathlib import Path

from fli_demo.guided_library_mcp import GuidedLibraryServer
from fli_demo.section_discovery import load_sections


def test_guidance_uptake_and_ordinary_source_equality(monkeypatch):
    repo = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(repo / "demo/section_discovery/evaluation"))
    panel = importlib.import_module("run_native_guided_depth")
    library = repo / "demo/source_context/libraries/confirm"
    case = next(c for c in json.loads((library / "evaluation/gold.json").read_text()) if c["id"] == "H02")
    corpus = library / "corpus"
    sections = {s.reference: s for s in load_sections(corpus)}
    for mode in panel.MODES:
        actual = GuidedLibraryServer(corpus, mode, 4)
        discovery = GuidedLibraryServer(corpus, "guided", 4)
        initial = {"query": case["question"]}
        hint = next(
            h for h in discovery.call("search_passages", initial)["nextReads"] if h["tool"] == "inspect_context"
        )
        calls = []
        for tool, args in [("search_passages", initial), (hint["tool"], hint["arguments"])]:
            packet = actual.call(tool, args)
            calls.append(
                {
                    "tool": tool,
                    "arguments": args,
                    "status": "completed",
                    "error": None,
                    "result": {"content": [{"text": json.dumps(packet)}], "structured_content": packet},
                }
            )
        _, actions = panel.inspect_calls(
            GuidedLibraryServer(corpus, mode, 4), {"answer": "", "calls": calls}, case, corpus, sections
        )
        _, augmented = panel.audit_suggestions(corpus, mode, actions, calls)
        first = augmented[0]
        assert (first["hintsShown"] > 0) == (mode == "guided")
        assert any(h["immediateNextCallMatch"] == "exact" for h in first["availableUnderGuidance"])
        assert first["sourceEquivalentPacketSHA256"] == actions[0]["responseSHA256"] or mode == "guided"
        edited = {
            "successfulEvidence": True,
            "tool": hint["tool"],
            "arguments": {"citation": hint["arguments"]["citation"]},
        }
        assert panel.uptake(hint, edited) == "same source and tool"
        assert panel.uptake(hint, {**edited, "successfulEvidence": False}) == "unfollowed"
