import json
import subprocess
import sys

import pytest

from fli_demo.masthead_source_mcp import library
from fli_demo.section_mcp import encoded
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES


def doc(path, name, masthead, *, title="Loan Returns", heading="Blue specimens", body="Keep the slate at the counter."):
    (path / name).write_text(f"# {title}\n\n{masthead}\n\n## {heading}\n\n{body}\n")


def additions(path, mode, matches):
    reader = library(path, mode)
    base = []
    for name in matches:
        section = next(s for s in reader.sections.values() if s.document.name == name and len(s.path) == 3)
        base.append(section.evidence(section.end, section.end))
    return reader.context.attachments(base, "What happens to the slate?")


def specials(add):
    return {k: r for k, (_, r, _) in add.items() if "masthead" in r or "first_lines" in r}


def test_gated_peers_include_distinct_original_mark_and_issuing_branch(tmp_path):
    doc(tmp_path, "ochre.md", "Clover Printing Rooms · Upper branch · 11 May 2028  \nFile under the saffron square.")
    doc(tmp_path, "blue.md", "Clover Printing Rooms · Upper branch · 4 June 2028  \nFile under the blue square.")
    doc(tmp_path, "red.md", "Clover Printing Rooms · Lower branch · 5 June 2028  \nFile under the red square.")
    row = specials(additions(tmp_path, "masthead_context", ["blue.md"]))
    assert ("blue.md", 4) in row and row["ochre.md", 4] == "same_source_label_masthead"
    assert not any(f == "red.md" for f, _ in row)
    flat = specials(additions(tmp_path, "first_lines", ["blue.md"]))
    assert {f for f, _ in flat} == {"blue.md"}


def test_short_affiliation_followed_by_separate_date_and_east_asian_text(tmp_path):
    for name, day in [("one.md", 1), ("two.md", 2)]:
        doc(tmp_path, name, f"東水資料館\n\n2029年6月{day}日", title="受付記録", heading="標本受取", body="棚へ戻す。")
    result = specials(additions(tmp_path, "masthead_context", ["one.md"]))
    assert result["one.md", 5] == "duplicate_title_source_masthead"
    assert result["two.md", 5] == "same_source_label_masthead"


@pytest.mark.parametrize(
    "lead",
    [
        "",
        "A short opening example.",
        "The clerk brought a sample plate to the hall on 7 June 2025.",
        "An opening narrative on 7 June 2025 " + ("describes the volunteer's route " * 30) + ".",
    ],
)
def test_missing_or_body_openings_do_not_supply_an_edition(lead, tmp_path):
    doc(tmp_path, "a.md", lead)
    doc(tmp_path, "b.md", "A different illustrative case from the 2026 harvest.")
    assert not specials(additions(tmp_path, "masthead_context", ["a.md"]))


def test_identical_mastheads_or_single_title_leave_existing_context_exact(tmp_path):
    for n in ("a.md", "b.md"):
        doc(tmp_path, n, "Willow Guild · Issued 4 May 2028")
    doc(tmp_path, "c.md", "Orchid Circle · Issued 5 March 2029", title="Rail Passes")
    for ids in [["a.md"], ["c.md"]]:
        assert additions(tmp_path, "masthead_context", ids) == additions(tmp_path, "governing_context", ids)


def test_non_institutional_segment_cannot_link_unrelated_templates(tmp_path):
    for n, year in [("a.md", 2024), ("b.md", 2026)]:
        doc(tmp_path, n, f"First edition · Issued in {year}")
    row = specials(additions(tmp_path, "masthead_context", ["a.md"]))
    assert {k[0] for k in row} == {"a.md"}
    doc(tmp_path, "other.md", "Willow Guild · 2024", title="Different")
    doc(tmp_path, "third.md", "Willow Guild · 2025", title="Different", heading="Other subject")
    assert {k[0] for k in specials(additions(tmp_path, "masthead_context", ["other.md"]))} == {"other.md"}


def test_several_possible_peers_remain_source_scoped(tmp_path):
    for i in range(3):
        doc(tmp_path, f"part{i}.md", f"Elm Guild · 20 May 202{i}")
    r = specials(additions(tmp_path, "masthead_context", ["part0.md"]))
    assert {k[0] for k in r} == {"part0.md"}


@pytest.mark.parametrize("arm", ["plain", "governing_context", "first_lines", "masthead_context"])
def test_real_protocol_exposes_only_source_text_and_same_ranked_hits(arm, tmp_path):
    doc(tmp_path, "first.md", "North Branch · Issued 5 May 2027")
    doc(tmp_path, "second.md", "North Branch · Issued 2 July 2027")
    q = "What does the desk do with the slate?"
    msgs = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "clientInfo": {"name": "t", "version": "1"},
                "capabilities": {},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": q}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "fli_demo.masthead_source_mcp", "--arm", arm, "--corpus", str(tmp_path)],
        input="\n".join(json.dumps(dict(m, jsonrpc="2.0")) for m in msgs) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    replies = {r["id"]: r for r in map(json.loads, proc.stdout.splitlines())}
    assert [t["name"] for t in replies[2]["result"]["tools"]] == ["search_passages"]
    packet = replies[3]["result"]["structuredContent"]
    assert packet == library(tmp_path, arm).search(q)
    base = library(tmp_path, "plain").search(q)["sources"]
    assert packet["sources"][: len(base)] == base
    extra = packet["sources"][len(base) :]
    assert len(extra) <= MAX_EXTRA_RANGES and sum(len(encoded(s).encode()) + 1 for s in extra) <= MAX_EXTRA_BYTES
    assert sum(len(s["text"].encode()) for s in extra) <= MAX_EXTRA_TEXT_BYTES
