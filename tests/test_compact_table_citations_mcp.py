import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import tiktoken

from fli_demo.compact_table_citations_mcp import (
    COMPACT_HELP,
    CitationAliases,
    CompactRowServer,
    annotated_sources,
)
from fli_demo.row_header_citations_mcp import ROW_HELP, RowHeaderServer
from fli_demo.tabular_library_mcp import TabularServer

SAMPLE = """# Lake report

| Site | April | May |
| --- | --- | --- |
| Alder | 12 | 6 |
| Birch | 54 | 3 |

## East branch

| Site | May | April |
| --- | --- | --- |
| Alder | 12 | 6 |
"""


@pytest.fixture
def corpus(tmp_path):
    path = tmp_path / "corpus"
    path.mkdir()
    (path / "lake.md").write_text(SAMPLE)
    return path


def search(server, question="Alder"):
    return server.call("search_passages", {"query": question})


def open_row(server, who, **kwargs):
    return server.call("open_row_citation", {"citation": who, **kwargs})


def test_same_search_sources_and_header_selection(corpus):
    plain = search(TabularServer(corpus))
    long_reader = RowHeaderServer(corpus)
    compact = CompactRowServer(corpus)
    before, after = search(long_reader), search(compact)
    assert {k: v for k, v in after.items() if k != "rowCitations"} == plain
    assert {doc: set(refs) for doc, refs in after["rowCitations"].items()} == {
        doc: set(refs) for doc, refs in before["rowCitations"].items()
    }
    assert len(set(after["rowCitations"]["lake.md"].values())) == 3
    for n, alias in after["rowCitations"]["lake.md"].items():
        token = compact.citation_aliases.canonical(alias)
        assert (
            open_row(compact, token)["sources"]
            == open_row(long_reader, before["rowCitations"]["lake.md"][n])["sources"]
        )
    assert search(compact)["rowCitations"] == after["rowCitations"]


def test_revision_boundaries_and_saved_alias_scope(corpus, tmp_path):
    first = CompactRowServer(corpus, library_id="dept-A")
    alias = search(first)["rowCitations"]["lake.md"]["5"]
    answer = first.bind_answer(f"The April count was 12. [{alias}]")
    target = answer["citations"][alias]
    assert answer["canonicalAnswer"] == f"The April count was 12. [{target}]"
    header_row = open_row(first, target)["sources"]
    # Reopen in a new process from a relocated corpus with an unrelated file and new row numbering in that file.
    second_path = tmp_path / "copy"
    shutil.copytree(corpus, second_path)
    (second_path / "appendix.md").write_text(SAMPLE)
    second = CompactRowServer(second_path, library_id="dept-A")
    search(second)
    assert open_row(second, target)["sources"] == header_row
    assert open_row(second, alias, binding=answer)["sources"] == header_row
    with pytest.raises(ValueError, match="saved answer binding"):
        open_row(second, alias)
    with pytest.raises(ValueError, match="library or document revision"):
        open_row(CompactRowServer(second_path, library_id="dept-B"), alias, binding=answer)
    with pytest.raises(ValueError, match="coordinates"):
        open_row(second, target.replace("-5-", "-6-"))
    # Even changing only the original header invalidates the old receipt.
    (second_path / "lake.md").write_text(SAMPLE.replace("April", "June"))
    with pytest.raises(ValueError, match="library or document revision"):
        open_row(CompactRowServer(second_path, library_id="dept-A"), target)


def test_two_docs_and_two_searches_cannot_reassign_same_alias(corpus):
    (corpus / "other.md").write_text(SAMPLE.replace("Alder", "Quartz"))
    server = CompactRowServer(corpus)
    a = search(server, "Alder")["rowCitations"]["lake.md"]["5"]
    b = search(server, "Quartz")["rowCitations"]["other.md"]["5"]
    out = server.call("bind_answer_citations", {"answer": f"Compare [{a}, {b}]."})
    assert len(out["citations"]) == 2
    assert open_row(server, b, binding=out)["sources"][1]["document"] == "other.md"
    assert open_row(server, a, binding=out)["sources"][1]["document"] == "lake.md"
    assert open_row(server, a, binding=out)["sources"][1]["text"] == "| Alder | 12 | 6 |\n"


def test_answer_binding_shape_errors(corpus):
    server = CompactRowServer(corpus)
    a = search(server)["rowCitations"]["lake.md"]["5"]
    out = server.bind_answer(f"Figure [{a}]. Unknown [R473].")
    assert out["unresolved"] == ["R473"]
    assert "Unknown [R473]." in out["canonicalAnswer"]
    with pytest.raises(ValueError, match="does not belong"):
        open_row(server, "R473", binding=out)
    for k, wrong in {
        "answer": "other",
        "canonicalAnswer": "different",
        "bindingSHA256": "bad",
        "citations": {a: "different"},
    }.items():
        changed = {**out, k: wrong}
        with pytest.raises(ValueError, match="changed"):
            open_row(server, a, binding=changed)
    for args in ({}, {"answer": 1}, {"answer": "a", "extra": False}):
        with pytest.raises(ValueError):
            server.call("bind_answer_citations", args)
    with pytest.raises(ValueError):
        open_row(server, "fake")
    with pytest.raises(ValueError):
        open_row(server, out["citations"][a], binding=out)


def test_binding_preserves_literal_codes_and_citation_groups(corpus):
    with (corpus / "lake.md").open("a") as f:
        f.write("\nThe source calls this reservoir R1. Here is its literal code [R2].\n")
    server = CompactRowServer(corpus)
    packet = search(server)
    assert {"R1", "R2"}.isdisjoint(packet["rowCitations"]["lake.md"].values())
    aliases = CitationAliases()
    assert aliases.map_rows({"d": {"1": "alpha", "2": "beta", "3": "alpha"}}) == {
        "d": {"1": "R1", "2": "R2", "3": "R1"}
    }
    body = "R1 is a literal code. [R1, R2] (R2; R1) 【R2】 [R1, L25] [R1.md:L5] [R123] ERR1."
    out = aliases.bind_answer(body)
    assert (
        out["canonicalAnswer"]
        == "R1 is a literal code. [alpha, beta] (beta; alpha) 【beta】 [alpha, L25] [R1.md:L5] [R123] ERR1."
    )
    assert out["citations"] == {"R1": "alpha", "R2": "beta"} and out["unresolved"] == ["R123"]


def test_short_rows_show_less_than_half_the_long_annotation_overhead(corpus):
    data = "# Counts\n\n| Site | Count |\n| --- | --- |\n" + "".join(f"| Sample {i} | {i * 5} |\n" for i in range(151))
    (corpus / "counts.md").write_text(data)
    compact = CompactRowServer(corpus)
    prior = RowHeaderServer(corpus)
    q = "What is the count for sample 77?"
    new, old = search(compact, q), search(prior, q)
    encode = tiktoken.get_encoding("cl100k_base").encode

    def size(rows):
        return sum(len(encode(r["text"])) for r in rows)

    base = size(new["sources"])
    assert len(compact.citation_aliases.issued) >= 20
    new_overhead = len(encode(COMPACT_HELP)) + size(annotated_sources(new)) - base
    old_overhead = len(encode(ROW_HELP)) + size(annotated_sources(old)) - base
    assert 0 < new_overhead < old_overhead / 2


def test_validation_and_budget(corpus):
    server = CompactRowServer(corpus, max_calls=2)
    alias = search(server)["rowCitations"]["lake.md"]["5"]
    saved = server.bind_answer(f"[{alias}]")
    open_row(server, alias, binding=saved)
    with pytest.raises(ValueError, match="allowance"):
        open_row(server, alias, binding=saved)
    restored = CompactRowServer(corpus)
    session = server.session_record()
    corrupt = copy.deepcopy(session)
    corrupt["citations"].clear()
    with pytest.raises(ValueError, match="changed"):
        restored.restore_session(corrupt)
    restored.restore_session(session)
    assert restored.bind_answer(f"[{alias}]") == saved
    with pytest.raises(ValueError, match="fresh reader"):
        restored.restore_session(session)
    with pytest.raises(ValueError):
        CompactRowServer(corpus, library_id="   ")


def test_mcp_and_cross_process_durable_bindings(corpus, tmp_path):
    cmd = [
        sys.executable,
        "-m",
        "fli_demo.compact_table_citations_mcp",
        "--corpus",
        str(corpus),
        "--library-id",
        "lakes",
    ]
    init = {
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
    }
    ready = {"method": "notifications/initialized"}
    request = {"id": 2, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": "Alder"}}}
    stdin = "".join(json.dumps({"jsonrpc": "2.0", **v}) + "\n" for v in (init, ready, request))
    result = subprocess.run(cmd, input=stdin, capture_output=True, text=True, check=True, timeout=10)
    start, search_result = [json.loads(x)["result"] for x in result.stdout.splitlines()]
    assert COMPACT_HELP in start["instructions"]
    pack = search_result["structuredContent"]
    alias = pack["rowCitations"]["lake.md"]["5"]
    assert json.loads(search_result["content"][0]["text"])["sources"] == annotated_sources(pack)
    session, binding = tmp_path / "session.json", tmp_path / "binding.json"
    text = subprocess.check_output(cmd + ["--search", "Alder", "--save-session", str(session)], text=True)
    assert f"[{alias}] | Alder | 12 | 6 |" in text
    answer = subprocess.check_output(
        cmd + ["--bind-answer", f"count 12 [{alias}]", "--session", str(session)], text=True
    )
    binding.write_text(answer)
    opened = json.loads(subprocess.check_output(cmd + ["--open", alias, "--binding", str(binding)], text=True))
    assert [s["start_line"] for s in opened["sources"]] == [3, 5]
    assert Path(session).is_file()
