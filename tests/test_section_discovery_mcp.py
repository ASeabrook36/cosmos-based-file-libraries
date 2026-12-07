"""Source/hint isolation, navigation parity and MCP wire tests using synthetic documents."""

import hashlib
import json
import subprocess
import sys

import pytest

from fli_demo.section_discovery import ARMS, READ_CHARS, Library, inventory, load_sections
from fli_demo.section_mcp import PROTOCOL


@pytest.fixture
def corpus(tmp_path):
    files = tmp_path / "corpus"
    files.mkdir()
    (files / "alpha.md").write_bytes(
        "Preface in Québec.\r\n# Service\r\n## Limits\r\nThe parcel budget is forty.\r\n\r\n"
        "```md\r\n# This is a code sample\r\n```\r\n## Exceptions\r\nAn officer may waive the cap.\r\n".encode()
    )
    (files / "bravo.md").write_text("# Service\n## Limits\nThe invoice budget is twelve.\n", encoding="utf-8")
    by_doc = inventory(load_sections(files))
    desc = {
        "documents": {
            doc["document"]: {
                "source_sha256": doc["source_sha256"],
                "sections": {
                    node["id"]: (
                        "Escalate a ceiling" if node["heading_path"][-1] == "Exceptions" else "General guidance"
                    )
                    for node in doc["sections"]
                },
            }
            for doc in by_doc
        }
    }
    summaries = tmp_path / "descriptions.json"
    summaries.write_text(json.dumps(desc))
    return files, summaries


def test_index_preserves_exact_source_lines_and_same_baseline(corpus):
    files, summaries = corpus
    libraries = [Library(files, arm, summaries) for arm in ARMS]
    for query in ("caps", "service invoice budget", "Escalate a ceiling", "Δ"):
        searches = [library.search(query) for library in libraries]
        assert searches == [searches[0]] * len(libraries)
    hits = libraries[0].search("parcel")["sources"]
    assert len(hits) == 1
    hit = hits[0]
    assert hit["heading_path"] == ["alpha.md", "Service", "Limits"]
    assert hit["citation"] == "alpha.md:L3-L8"
    original = (files / "alpha.md").read_bytes()
    assert hit["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert hit["text"] == b"".join(original.splitlines(keepends=True)[2:8]).decode()
    for library in libraries:
        assert library.read(hit["reference"])["sources"] == hits


def test_descriptions_are_searchable_as_hints_only(corpus):
    files, summaries = corpus
    described = Library(files, "descriptions", summaries)
    candidates = described.search("escalate", sections=True)["sections"]
    assert len(candidates) == 1
    card = candidates[0]
    assert card["description"] == "Escalate a ceiling"
    assert "text" not in card and "citation" not in card
    exact = described.read(card["reference"])["sources"][0]
    assert exact["text"] == "## Exceptions\r\nAn officer may waive the cap.\r\n"
    assert described.search("escalate")["sources"] == []
    headings = Library(files, "headings")
    assert headings.search("escalate", sections=True)["sections"] == []
    assert headings.read(card["reference"]) == described.read(card["reference"])
    with pytest.raises(ValueError, match="unavailable"):
        Library(files, "passages").search("cap", sections=True)


def test_changed_source_and_incomplete_summaries_refuse_stale_bindings(corpus):
    files, summaries = corpus
    initial = Library(files, "descriptions", summaries)
    ref = initial.search("parcel")["sources"][0]["reference"]
    previous = initial.read(ref)
    with (files / "alpha.md").open("a", encoding="utf-8") as f:
        f.write("Changed\n")
    assert initial.read(ref) == previous
    with pytest.raises(ValueError, match="stale"):
        Library(files, "descriptions", summaries)
    with pytest.raises(ValueError, match="stale"):
        Library(files, "headings").read(ref)
    descriptions = json.loads(summaries.read_text())
    del descriptions["documents"]["bravo.md"]
    summaries.write_text(json.dumps(descriptions))
    with pytest.raises(ValueError, match="cover exactly"):
        Library(files, "descriptions", summaries)


def test_paginated_scope_and_bounds(tmp_path):
    lines = ["# Long\n", *[f"{i:03} filing {'z' * 115}\n" for i in range(83)], "# Sibling\n", "secret in sibling\n"]
    (tmp_path / "book.md").write_text("".join(lines))
    lib = Library(tmp_path, "headings")
    result = lib.search("Long", sections=True)["sections"][0]
    ref = result["reference"]
    page = lib.read(ref)
    first = page["sources"][0]
    assert not page["complete_section"] and len(first["text"]) <= READ_CHARS
    second = lib.read(ref, page["next_start_line"])
    assert second["next_start_line"] is None and not second["complete_section"]
    assert first["text"] + second["sources"][0]["text"] == "".join(lines[:-2])
    assert first["end_line"] + 1 == second["sources"][0]["start_line"]
    for line in (0, len(lines), -1, True, "1"):
        with pytest.raises(ValueError, match="outside"):
            lib.read(ref, line)


def test_excessive_metadata_refuses_an_ambiguous_shortened_path(tmp_path):
    (tmp_path / "book.md").write_text("# " + "é" * 2200 + "\nSource.\n")
    with pytest.raises(ValueError, match="metadata is too large"):
        Library(tmp_path, "headings")


def test_stdio_client_lifecycle_tools_and_bad_call(corpus):
    files, summaries = corpus
    calls = [
        {"id": 1, "method": "tools/list"},
        {
            "id": 2,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "wire-test", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 3, "method": "tools/list"},
        {"id": 4, "method": "tools/call", "params": {"name": "find_sections", "arguments": {"query": "escalate"}}},
        {"id": 5, "method": "tools/call", "params": {"name": "read_source", "arguments": {"reference": "stale"}}},
        {"id": 6, "method": "ping"},
    ]
    requests = [json.dumps({"jsonrpc": "2.0", **call}) for call in calls]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fli_demo.section_mcp",
            "--arm",
            "descriptions",
            "--corpus",
            str(files),
            "--descriptions",
            str(summaries),
        ],
        input="\n".join(requests) + "\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    replies = {msg["id"]: msg for msg in map(json.loads, result.stdout.splitlines())}
    assert replies[1]["error"]["code"] == -32600
    assert replies[2]["result"]["protocolVersion"] == PROTOCOL
    assert {t["name"] for t in replies[3]["result"]["tools"]} == {"search_passages", "find_sections", "read_source"}
    search = replies[4]["result"]
    assert json.loads(search["content"][0]["text"]) == search["structuredContent"]
    assert search["structuredContent"]["sections"][0]["description"] == "Escalate a ceiling"
    assert replies[5]["result"]["isError"]
    assert replies[6]["result"] == {}
    assert result.stderr == ""
