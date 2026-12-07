import json
import subprocess
import sys

import pytest

from fli_demo.section_discovery import Library
from fli_demo.section_links_mcp import LinkedLibrary, codes
from fli_demo.section_mcp import Server

Q = "cobalt spindle pressure"


def corpus(folder, pointer, *, content=None, common=""):
    names = {
        "start.md": "# Intake desk\n## Instrument\nThe cobalt spindle pressure procedure uses " + pointer + ".\n",
        "old.md": "# Ledger book\n## Earlier entry\n"
        + (content or "V-818 is stamped JAN and assigned to Umber.")
        + "\n",
        "new.md": "# Ledger book\n## Later entry\n" + (content or "V-818 is stamped MAY and assigned to Wheat.") + "\n",
        "fern.md": "# Fern notes\n## First line\nFerns are green.\n## Ribbon markers\nLilac ribbons mark this tray.\n",
        **{
            f"side{i}.md": f"# Gallery {i}\n## Bench\nA spindle is stored here, along with colored chips.\n"
            for i in range(5)
        },
    }
    for name, body in names.items():
        (folder / name).write_text(body + common, encoding="utf-8")
    return [LinkedLibrary(folder, a) for a in ("global_evidence", "linked_evidence")]


def test_codes_are_literal_source_labels():
    assert codes("REG/24-A, V-818; AB12. VX-JAN, 2025-01-17, and plan-38.") == {"REG/24-A", "V-818", "AB12"}


def test_code_joins_put_both_editions_in_equal_slots(tmp_path):
    control, graph = corpus(tmp_path, "V-818")
    raw = Library(tmp_path, "headings")
    first = raw.search(Q)["sources"]
    assert control.search(Q) == graph.search(Q) == raw.search(Q)
    assert (
        control.search(Q, sections=True)["sections"]
        == graph.search(Q, sections=True)["sections"]
        == raw.search(Q, sections=True)["sections"]
    )
    assert len(first) == 3
    next_global = [source["document"] for source, _ in control.extra(Q)]
    assert len(next_global) == 2 and not {"old.md", "new.md"}.intersection(next_global)
    linked = graph.extra(Q)
    assert {s["document"] for s, reason in linked} == {"old.md", "new.md"}
    assert all(
        r["kind"] == "shared_code" and r["literal"] == "V-818" and r["seed_citation"].startswith("start.md:")
        for _, r in linked
    )
    for s, _ in linked:
        data = (tmp_path / s["document"]).read_text().splitlines(keepends=True)
        assert s["text"] == "".join(data[s["start_line"] - 1 : s["end_line"]])
        assert graph.read(s["reference"])["sources"][0]["source_sha256"] == s["source_sha256"]
    assert {s["citation"] for s, _ in linked}.isdisjoint({s["citation"] for s in first})


@pytest.mark.parametrize(
    "pointer,kind,fragment",
    [
        ("[entry](fern.md#ribbon-markers)", "markdown_link", "Lilac ribbons"),
        ("Fern Notes", "document_name", "Ferns are green"),
    ],
)
def test_literal_reference_follows_original_source(tmp_path, pointer, kind, fragment):
    _, graph = corpus(tmp_path, pointer)
    matches = [(s, r) for s, r in graph.extra(Q) if r["kind"] == kind]
    assert len(matches) == 1 and fragment in matches[0][0]["text"]
    assert graph.extra(Q)[1][1]["kind"] == "global_rank"


@pytest.mark.parametrize(
    "pointer",
    ["Ledger book", "[entry](fern.md#not-present)", "[entry](../fern.md)", "[url](https://example.com/fern.md)"],
)
def test_unresolvable_or_ambiguous_titles_backfill_identical_global_results(tmp_path, pointer):
    control, graph = corpus(tmp_path, pointer, content="Recorded value.", common=" All records carry COMMON-5.\n")
    assert control.extra(Q) == graph.extra(Q)


def test_incoming_reference_preserves_source_and_no_match_has_no_unearned_slot(tmp_path):
    control, graph = corpus(tmp_path, "bench")
    (tmp_path / "change.md").write_text(
        "# Status notice\nAn erratum applies to [the instrument](start.md#instrument).\n"
    )
    graph = LinkedLibrary(tmp_path, "linked_evidence")
    assert any(r["kind"] == "incoming_markdown_link" and s["document"] == "change.md" for s, r in graph.extra(Q))
    for lib in (control, graph):
        assert lib.extra("unfindablezzz") == lib.extra("---") == []
        with pytest.raises(ValueError):
            lib.search(" ", sections=True)


def test_real_stdio_discovery_response_matches_mode_without_leaking_explain_fields(tmp_path):
    _, graph = corpus(tmp_path, "V-818")
    client = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "clientInfo": {"name": "test", "version": "1"},
                "capabilities": {},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "find_sections", "arguments": {"query": Q}},
        },
    ]
    cmd = [sys.executable, "-m", "fli_demo.section_links_mcp", "--arm", "linked_evidence", "--corpus", str(tmp_path)]
    ret = subprocess.run(
        cmd, input="".join(json.dumps(m) + "\n" for m in client), text=True, capture_output=True, check=True, timeout=15
    )
    got = json.loads(ret.stdout.splitlines()[-1])["result"]["structuredContent"]
    assert got == Server(graph).call("find_sections", {"query": Q})
    assert len(got["sources"]) == 2 and all("selection" not in s for s in got["sources"])
    audit = json.loads(subprocess.check_output(cmd + ["--explain", Q], text=True, timeout=15))
    assert [v["citation"] for v in audit] == [s["citation"] for s in got["sources"]]
