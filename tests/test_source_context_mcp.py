import json
import subprocess
import sys

import pytest

from fli_demo.section_discovery import Library
from fli_demo.section_mcp import encoded
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES, source_groups, table_cells
from fli_demo.source_context_mcp import ContextLibrary, server


def write(corpus, name, text):
    (corpus / name).write_bytes(text.encode())


def seed(library, file, start, end=None):
    end = end or start
    owner = next(s for s in library.sections.values() if s.document.name == file and s.start <= start <= end <= s.end)
    return owner.evidence(start, end)


def attached(library, seed_rows, query="When may I move the Indigo papers?", governing=True):
    added = library.context.attachments(seed_rows, query, governing=governing)
    covered = {(s["document"], n) for s in seed_rows for n in range(s["start_line"], s["end_line"] + 1)}
    ranges = [line.section.evidence(line.number, end) for line, end, _ in source_groups(added, covered)]
    for r in ranges:
        assert {(r["document"], n) for n in range(r["start_line"], r["end_line"] + 1)}.isdisjoint(covered)
        assert r["text"] == library.sections[r["reference"]].document.read(r["start_line"], r["end_line"])
    assert len(ranges) <= MAX_EXTRA_RANGES
    assert sum(len(encoded(r).encode()) + 1 for r in ranges) <= MAX_EXTRA_BYTES
    assert sum(len(r["text"].encode()) for r in ranges) <= MAX_EXTRA_TEXT_BYTES
    return ranges


def lines(rows, doc):
    return {n for r in rows if r["document"] == doc for n in range(r["start_line"], r["end_line"] + 1)}


@pytest.fixture
def library(tmp_path):
    write(
        tmp_path,
        "indigo.md",
        "# Glassworks edition B\r\n\r\n## Northern intake\r\n\r\n### Signatures\r\n\r\n"
        "Put Indigo papers into the lacquer box under measure G-76.\r\n"
        "\r\n## Southern intake\r\n\r\n### Signatures\r\n\r\nUse the yellow bag.\r\n",
    )
    write(
        tmp_path,
        "dates.md",
        "# Glassworks notices\n\n## Adopted and proposed instruments\n\n"
        "| Entry | Date clock | Valid from | Status |\n| :--- | --- | ---: | --- |\n"
        "| Glassworks A | ticket submitted | 2 May 2026 | replaced at close of 7 June |\n"
        "| Glassworks B | ticket submitted | 8 June 2026 | adopted |\n"
        "| G-76 | request made, B Glassworks entries only | 12 June 2026 | provisional |\n"
        "| G-67 | request made | 11 May 2026 | proposed only |\n",
    )
    return ContextLibrary(tmp_path)


def test_nested_original_headings_and_table_governance(library):
    local = attached(library, [seed(library, "indigo.md", 7)], governing=False)
    assert {1, 3, 5} <= lines(local, "indigo.md")
    assert not lines(local, "dates.md")
    got = attached(library, [seed(library, "indigo.md", 7)])
    assert {1, 3, 5, 8, 9} <= lines(got, "dates.md")
    assert 7 not in lines(got, "dates.md") and 10 not in lines(got, "dates.md")
    assert all("Southern" not in row["text"] for row in got)
    southern = attached(library, [seed(library, "indigo.md", 13)], governing=False)
    assert {1, 9, 11} <= lines(southern, "indigo.md")
    assert 3 not in lines(southern, "indigo.md")


def test_mixed_register_resolves_specific_prerequisite(library):
    result = attached(library, [seed(library, "dates.md", 9)])
    assert {1, 3, 5, 8} <= lines(result, "dates.md")
    assert not {7, 10} & lines(result, "dates.md")


def test_local_headings_and_header_for_row_in_long_multipage_table(tmp_path):
    body = ["# Venue fees", "## Evening programme", "| Entry | Fee |", "| --- | --- |"]
    body += [f"| {n} {'Copper instrument ' * 4} | {n + 40} |" for n in range(44)]
    body += ["| Teal vernissage procession | 86 |"]
    write(tmp_path, "fees.md", "\n".join(body) + "\n")
    baseline = Library(tmp_path, "passages").search("teal vernissage procession")["sources"]
    lib = ContextLibrary(tmp_path)
    packet, why = lib.packet("teal vernissage procession")
    assert packet["sources"][: len(baseline)] == baseline
    assert baseline[0]["start_line"] > 3
    assert {1, 2, 3} <= lines(packet["sources"], "fees.md")
    assert any(r["relation"] == "table_columns" for entry in why for r in entry["selection"])


def test_duplicate_code_across_registers_needs_discriminating_scope(tmp_path):
    for name in ("amber", "cobalt"):
        write(tmp_path, name + ".md", f"# {name} schedule\n\n| Rule | Effective |\n| --- | --- |\n| V-77 | 2028 |\n")
    write(tmp_path, "steps.md", "# Workshop\n## Returning assets\nPlace the receipt under V-77.\n")
    lib = ContextLibrary(tmp_path)
    evidence = [seed(lib, "steps.md", 3)]
    ambiguous = attached(lib, evidence, "When may I return my asset?")
    assert {k["document"] for k in ambiguous} == {"steps.md"}
    scoped = attached(lib, evidence, "When is the amber asset returned?")
    assert 5 in lines(scoped, "amber.md") and not lines(scoped, "cobalt.md")


def test_narrative_date_declaration_uses_scope_and_skips_fenced_examples(tmp_path):
    write(
        tmp_path,
        "text.md",
        "# Violet programme\nEffective from 8 May 2027.\n## Tickets\nChoose two seats.\n"
        "## Receipts\nEffective from 18 June 2027 for receipts only.\n"
        "```\n| Rule | Effective |\n| --- | --- |\n| Violet programme | 1 January 2057 |\n```\n",
    )
    lib = ContextLibrary(tmp_path)
    rows = attached(lib, [seed(lib, "text.md", 4)])
    assert 2 in lines(rows, "text.md")
    assert 6 not in lines(rows, "text.md")
    assert not lib.context.tables


def test_context_has_strict_utf8_and_wire_caps_with_long_metadata(tmp_path):
    write(tmp_path, "map.md", "# Parcel " + "銅" * 650 + "\n## Release\nReturn blue prism ticket.\n")
    body = "# Register\n| Instrument | Valid from |\n| --- | --- |\n"
    body += "| Parcel | 2026 " + "鐵" * 600 + " |\n"
    write(tmp_path, "register.md", body)
    lib = ContextLibrary(tmp_path)
    rows = attached(lib, [seed(lib, "map.md", 3)])
    assert 1 not in lines(rows, "map.md")
    assert 4 not in lines(rows, "register.md")
    assert lib.search("nevermatchedzzz")["sources"] == []


def test_original_schema_and_live_stdio(tmp_path, library):
    control = server(tmp_path, "passages")
    query = "Indigo papers"
    baseline = control.call("search_passages", {"query": query})
    options = {"protocolVersion": "2025-06-18", "clientInfo": {"name": "verify", "version": "1"}, "capabilities": {}}
    messages = [
        {"id": 1, "method": "initialize", "params": options},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": query}}},
        {"id": 4, "method": "tools/call", "params": {"name": "read_source", "arguments": {}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "fli_demo.source_context_mcp", "--corpus", str(tmp_path), "--arm", "context"],
        input="\n".join(json.dumps(dict(m, jsonrpc="2.0")) for m in messages),
        text=True,
        capture_output=True,
        check=True,
    )
    replies = {v["id"]: v for v in map(json.loads, proc.stdout.splitlines())}
    assert replies[2]["result"]["tools"] == control.tool_list()
    packet = replies[3]["result"]["structuredContent"]
    assert packet == json.loads(replies[3]["result"]["content"][0]["text"]) == library.search(query)
    assert packet["sources"][: len(baseline["sources"])] == baseline["sources"]
    assert set(packet) == {"kind", "sources"}
    assert replies[4]["error"]["code"] == -32602


def test_optional_outer_pipes_and_escaped_cells():
    assert table_cells(r"Item | Full\|partial | Status") == ("Item", r"Full\|partial", "Status")
    assert table_cells("one field") == ()


def test_repeated_subject_explicit_date_prioritizes_cited_rows_without_latest_bias(tmp_path):
    write(tmp_path, "handling.md", "# Indigo Mews\n## Handling\nPack the numbered violet envelopes.\n")
    body = ["# Validity ledger", "| From | Entry | Through |", "| --- | --- | --- |"]
    for n in range(1, 13):
        body.append(f"| {n} March 2028 | Indigo Mews | {n} March 2028 |")
    write(tmp_path, "ledger.md", "\n".join(body) + "\n")
    lib = ContextLibrary(tmp_path)
    for fmt in ["8 March 2028", "March 8, 2028", "2028-03-08"]:
        rows = attached(lib, [seed(lib, "handling.md", 3)], "Original transaction was on " + fmt)
        assert 11 in lines(rows, "ledger.md")
        assert 15 not in lines(rows, "ledger.md")
    from_register = attached(lib, [seed(lib, "ledger.md", 4)], "Which applies 8 March 2028?")
    assert 11 in lines(from_register, "ledger.md")
    with pytest.raises(ValueError):
        lib.search(" ")


def test_printed_alias_can_bind_register_even_when_document_titles_differ(tmp_path):
    write(tmp_path, "case.md", "# Printing practice\n## Carrying work\nSee the Narrow Crossing notice.\n")
    write(
        tmp_path,
        "governance.md",
        "# Calendar\n| Instrument | Applies from |\n| --- | --- |\n"
        "| NC-8, Narrow Crossing | 2027-01-05 |\n| NC-9, Narrow Crossing hold addendum | 2027-07-01 |\n",
    )
    lib = ContextLibrary(tmp_path)
    found = attached(lib, [seed(lib, "case.md", 3)])
    assert 4 in lines(found, "governance.md") and 5 not in lines(found, "governance.md")
