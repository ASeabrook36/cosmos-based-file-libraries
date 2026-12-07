import json
from pathlib import Path

import pytest

from fli_demo.section_evidence_mcp import POLICIES, SectionEvidenceLibrary
from fli_demo.section_mcp import Server

DEMO = Path(__file__).resolve().parents[1] / "demo/section_discovery"


@pytest.fixture(scope="module")
def libraries():
    libs = [SectionEvidenceLibrary(DEMO / "corpus", p, DEMO / "descriptions-reviewed.json") for p in POLICIES]
    yield libs
    for lib in libs:
        lib.db.close()


@pytest.mark.parametrize("query", ["worktree lock reason portable media", "head", "--", "unknownwordzzxx"])
def test_matched_supplement_slots_and_source_integrity(libraries, query):
    initial = [lib.search(query) for lib in libraries]
    assert all(p == initial[0] for p in initial)
    responses = [lib.search(query, sections=True) for lib in libraries]
    assert all(p["sections"] == responses[0]["sections"] for p in responses)
    empty, extra, routed = (p["sources"] for p in responses)
    assert empty == []
    assert len(extra) == len(routed) <= 2
    already = {s["citation"] for s in initial[0]["sources"]}
    for rows in (extra, routed):
        assert len({s["citation"] for s in rows}) == len(rows)
        for row in rows:
            assert row["citation"] not in already
            source = (DEMO / "corpus" / row["document"]).read_bytes().decode().splitlines(keepends=True)
            assert "".join(source[row["start_line"] - 1 : row["end_line"]]) == row["text"]


def test_supplement_uses_selected_sections_and_distinguishes_hint_from_source(libraries):
    arg = {"query": "reason for locking worktree portable storage"}
    hint, extra, routed = [Server(lib).call("find_sections", arg) for lib in libraries]
    assert len(routed["sources"]) == 2 and routed["sources"] != extra["sources"]
    assert routed["sections"] == hint["sections"]
    assert any(s["reference"] in {h["reference"] for h in hint["sections"]} for s in routed["sources"])
    assert all("citation" not in h for h in routed["sections"])
    assert all("description" not in s for s in routed["sources"])


def test_reviewed_descriptions_change_only_two_verified_labels():
    original, reviewed = [
        json.loads((DEMO / f).read_bytes())["documents"] for f in ("descriptions.json", "descriptions-reviewed.json")
    ]
    assert set(original) == set(reviewed)
    changed = set()
    for name, doc in reviewed.items():
        assert doc["source_sha256"] == original[name]["source_sha256"]
        assert doc["sections"].keys() == original[name]["sections"].keys()
        changed.update(
            (name, node) for node, value in doc["sections"].items() if value != original[name]["sections"][node]
        )
    assert changed == {("git-merge.md", "n4"), ("git-merge.md", "n13")}
