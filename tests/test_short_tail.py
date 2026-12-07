import json
from pathlib import Path

from fli_demo.section_discovery import Section, SourceDocument
from fli_demo.short_tail_mcp import ShortTailServer, original_suffix


def test_suffix_requires_complete_original_prefix_and_hard_byte_limit():
    def section(*lines):
        doc = SourceDocument("source.md", "a" * 64, tuple(line + "\n" for line in lines))
        return Section(doc, "n", ("source.md", "Rule"), 1, len(lines))

    sec = section("# Rule", "", "First statement", "Second statement", "", "Last pair one", "Last pair two")

    def seen(*n):
        return {("source.md", line) for line in n}

    assert original_suffix(sec, seen(1, 3, 4)) == sec.evidence(6, 7)
    assert original_suffix(sec, seen(1, 3, 4, 6)) == sec.evidence(7, 7)
    assert original_suffix(sec, seen(1, 3, 6, 7)) is None
    assert original_suffix(sec, seen(3, 4, 6, 7)) is None
    assert original_suffix(sec, seen(1)) is None
    assert original_suffix(section("# Rule", "Text", "é" * 300), seen(1, 2)) is None
    assert original_suffix(section("# Rule", "", "Last"), seen(1)) is None
    assert original_suffix(section("# Rule", "Text", "|---|---|"), seen(1, 2)) is None


def test_repacking_suffix_is_citable_once_on_development_case():
    lib = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/reserve"
    q = next(q["question"] for q in json.loads((lib / "evaluation/questions.json").read_text()) if q["id"] == "Z07")
    base, finish = (ShortTailServer(lib / "corpus", mode, 4) for mode in ["adaptive", "short_tail"])
    assert base.tools == finish.tools
    a, b = (s.call("search_passages", {"query": q}) for s in [base, finish])
    extra = b["sources"][-1]
    assert a["sources"] == b["sources"][:-1]
    assert extra["citation"] == "slips-02.md:L24-L24"
    assert "repacking, then reweigh" in extra["text"]
    again = finish.call("search_passages", {"query": q})
    assert extra not in again["sources"]
    assert finish.call("open_section", {"citation": extra["citation"]})["complete_section"]
