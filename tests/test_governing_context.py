import json
import subprocess
import sys

import pytest

from fli_demo.governing_context import date_window, descriptors, identity_column
from fli_demo.governing_source_mcp import library
from fli_demo.section_mcp import encoded
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES
from fli_demo.source_context_dates import dates


def seed(tmp_path, family, prefix, names=("First", "Revised")):
    for i, version in enumerate(names):
        action = ["shelve the slate", "replace the slate"][i]
        (tmp_path / f"{prefix}{i}.md").write_text(
            f"# {family}\n\n{version} impression · Issued 5 March 2030\n\n## Signal dispatch\n\n"
            "Read the coded signal from the scheduled east display.\n\n"
            "| Code | Slate action |\n| --- | --- |\n"
            f"| R | {action} |\n| P | return the slip |\n"
        )


def register(tmp_path, title, identity="Governing impression", date_col="Scheduled display date"):
    (tmp_path / "clock.md").write_text(
        f"# {title}\n\nChoose the impression using the booked display date.\n\n"
        f"| Notice entered | {date_col} | {identity} | Standing |\n| --- | --- | --- | --- |\n"
        "| 18 Mar 2030 | 1–20 Mar 2030 inclusive | First impression | Old |\n"
        "| 14 Mar 2030 | 21 Mar 2030 onward | Revised impression | Current |\n"
    )


def point(lib):
    row = next(s for s in lib.sections.values() if s.document.name == "blue1.md" and s.start <= 11 <= s.end)
    return [row.evidence(11, 11)]


def rows(lib, query):
    result = lib.context.attachments(point(lib), query)
    return {key: rel for key, (_, rel, _) in result.items()}


def test_edition_mastheads_and_governing_timing(tmp_path):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    register(tmp_path, "Cobalt signal dates")
    lib = library(tmp_path, "governing_context")
    w = rows(lib, "Code R on the 19 March 2030 scheduled display. Which slate action?")
    assert w["blue0.md", 3] == w["blue1.md", 3] == "edition_register_binding"
    assert w["clock.md", 5] == w["clock.md", 7] == "edition_register_binding"
    assert w["blue0.md", 9] == w["blue0.md", 11] == "edition_corresponding_row"
    assert ("blue0.md", 12) not in w
    # Query lists two candidate clock dates. Show their clocks; force no author-selected row.
    mixed = rows(lib, "Code R. The 19 March 2030 booking traveled on 22 March 2030.")
    assert all(v != "edition_corresponding_row" for v in mixed.values())
    # A matching code alone, a question without a historical clue, and an unknown code add no peer row.
    bare = rows(lib, "What does code R do?")
    assert not any(v.startswith("edition_") for v in bare.values())
    assert "edition_corresponding_row" not in rows(lib, "What happens to J on 19 March 2030?").values()


def test_anonymous_edition_labels_cannot_bridge_two_plausible_families(tmp_path):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    seed(tmp_path, "Copper Signal Ledger", "red")
    register(tmp_path, "Scheduled signal display ledger")
    lib = library(tmp_path, "governing_context")
    assert not lib.context.registers
    assert all(not v.startswith("edition_") for v in rows(lib, "Code R from 18 Mar 2030").values())


def test_explicit_unmatched_family_cannot_be_substituted_by_proximity(tmp_path):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    register(tmp_path, "Cobalt signal dates")
    path = tmp_path / "clock.md"
    path.write_text(
        path.read_text()
        .replace("| First impression", "| Unrelated ward, First impression")
        .replace("| Revised impression", "| Unrelated ward, Revised impression")
    )
    assert not library(tmp_path, "governing_context").context.registers


def test_matching_row_from_repeated_edition_supplies_the_correct_period(tmp_path):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    register(tmp_path, "Cobalt signal dates")
    path = tmp_path / "clock.md"
    path.write_text(
        path.read_text().replace("1–20 Mar 2030", "1–12 Mar 2030")
        + "| 19 Mar 2030 | 13–20 Mar 2030 inclusive | First impression | Continued |\n"
    )
    added = rows(library(tmp_path, "governing_context"), "Code R on 17 March 2030.")
    assert added["clock.md", 9] == "edition_register_binding"
    assert added["blue0.md", 11] == "edition_corresponding_row"


def test_dates_in_publication_column_never_choose_operating_rules(tmp_path):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    register(tmp_path, "Cobalt signal dates", date_col="Publication date")
    lib = library(tmp_path, "governing_context")
    assert all(e.window is None for entries in lib.context.registers.values() for e in entries)
    assert "edition_corresponding_row" not in rows(lib, "What about R on 19 March 2030?").values()
    assert not descriptors("Consolidated printing of June") and not descriptors("Signed issue")
    assert identity_column(("Scheduled date", "Issue date", "Governing impression", "Standing")) == 2
    assert date_window("Coverage", "at or after 00:00 on 21 March 2030")[0] == dates("21 March 2030")[0]
    assert date_window("Coverage", "immediately before 21 March 2030")[1] == dates("20 March 2030")[0]
    assert date_window("Coverage", "after 20 March 2030")[0] == dates("21 March 2030")[0]


@pytest.mark.parametrize("arm", ["plain", "nearby", "context", "governing_context"])
def test_original_passages_and_stdio(tmp_path, arm):
    seed(tmp_path, "Cobalt Signal Ledger", "blue")
    register(tmp_path, "Cobalt signal dates")
    query = "R on the 18 March 2030 scheduled display."
    expected = library(tmp_path, arm).search(query)["sources"]
    prefix = library(tmp_path, "plain").search(query)["sources"]
    assert expected[: len(prefix)] == prefix
    extra = expected[len(prefix) :]
    assert len(extra) <= MAX_EXTRA_RANGES
    assert sum(len(encoded(r).encode()) + 1 for r in extra) <= MAX_EXTRA_BYTES
    assert sum(len(r["text"].encode()) for r in extra) <= MAX_EXTRA_TEXT_BYTES
    for r in extra:
        raw = (tmp_path / r["document"]).read_text().splitlines()
        assert "\n".join(raw[r["start_line"] - 1 : r["end_line"]]) == r["text"]
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "clientInfo": {"name": "scope", "version": "1"},
                "capabilities": {},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": query}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "fli_demo.governing_source_mcp", "--arm", arm, "--corpus", str(tmp_path)],
        input="\n".join(json.dumps(dict(msg, jsonrpc="2.0")) for msg in messages) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    result = [json.loads(line) for line in proc.stdout.splitlines()][-1]
    assert result["result"]["structuredContent"]["sources"] == expected
