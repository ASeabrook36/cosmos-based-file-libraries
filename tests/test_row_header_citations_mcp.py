import json
import re
import shutil
import subprocess
import sys

import pytest

from fli_demo.row_header_citations_mcp import ROW_CITATION, RowHeaderServer, annotated_sources
from fli_demo.tabular_library_mcp import TabularServer

DOCUMENT = """# Intake

| Destination | Spring | Fall |
| --- | --- | --- |
| Juniper | 4 | 3 |
| Alder | 5 | 7 |

## Archive

| Destination | Fall | Spring |
| --- | --- | --- |
| Alder | 5 | 7 |
"""


@pytest.fixture
def corpus(tmp_path):
    folder = tmp_path / "corpus"
    folder.mkdir()
    (folder / "intake.md").write_text(DOCUMENT)
    return folder


def search(server, q="Alder"):
    return server.call("search_passages", {"query": q})


def test_search_marks_both_rows_and_preserves_the_sources(corpus):
    control = search(TabularServer(corpus))
    server = RowHeaderServer(corpus)
    packet = search(server)
    assert {k: v for k, v in packet.items() if k != "rowCitations"} == control
    marked = annotated_sources(packet)
    assert len(marked) == len(control["sources"])
    for original, view in zip(control["sources"], marked, strict=True):
        assert re.sub(r"(?m)^\[row-[0-9a-f]{12}-\d+\] ", "", view["text"]) == original["text"]
    headers = {5: 3, 6: 3, 12: 10}
    tokens = packet["rowCitations"]["intake.md"]
    assert set(tokens) == {str(n) for n in headers}
    assert len(set(tokens.values())) == len(headers)
    for n, h in headers.items():
        token = tokens[str(n)]
        assert ROW_CITATION.fullmatch(token)
        opened = server.call("open_row_citation", {"citation": "[" + token + "]"})
        assert opened["citation"] == token
        assert opened["kind"] == "table_row_with_headers"
        assert [(s["start_line"], s["end_line"]) for s in opened["sources"]] == [(h, h), (n, n)]
        assert all(s["document"] == "intake.md" for s in opened["sources"])
        assert [s["text"] for s in opened["sources"]] == [DOCUMENT.splitlines(True)[i - 1] for i in (h, n)]


def test_reopen_in_new_session_and_refuse_another_snapshot(corpus, tmp_path):
    initial = RowHeaderServer(corpus)
    token = search(initial)["rowCitations"]["intake.md"]["6"]
    copy = tmp_path / "copy"
    shutil.copytree(corpus, copy)
    query = {"citation": token}
    assert RowHeaderServer(copy).call("open_row_citation", query) == initial.call("open_row_citation", query)
    with pytest.raises(ValueError, match="Unknown"):
        initial.call("open_row_citation", {"citation": token[:-1] + "5"})
    (copy / "intake.md").write_text(DOCUMENT.replace("Spring", "Summer"))
    with pytest.raises(ValueError, match="Unknown"):
        RowHeaderServer(copy).call("open_row_citation", query)
    (copy / "intake.md").write_text(DOCUMENT)
    (copy / "other.md").write_text(DOCUMENT)
    other = RowHeaderServer(copy)
    with pytest.raises(ValueError, match="Unknown"):
        other.call("open_row_citation", query)
    for filename in ("intake.md", "other.md"):
        token = other.row_index[filename, 6]
        opened = other.call("open_row_citation", {"citation": token})
        assert {row["document"] for row in opened["sources"]} == {filename}


def test_no_citation_without_both_sources(corpus, monkeypatch):
    server = RowHeaderServer(corpus)
    row = server.owners["intake.md", 6].evidence(6, 6)
    wrong_header = server.owners["intake.md", 10].evidence(10, 10)
    for sources in ([row], [wrong_header, row], [wrong_header]):
        ordinary = {"kind": "source_passages", "sources": sources}
        monkeypatch.setattr(TabularServer, "_local_context", lambda _s, _q, packet=ordinary: packet)
        assert search(server) == ordinary


def test_ambiguous_table_headers_fenced_and_prose_are_left_alone(corpus):
    source = """# Shapes

| Type | Rate | Rate |
| --- | --- | --- |
| Alder | 12 | 13 |

| Type | | Rate |
| --- | --- | --- |
| Alder | 12 | 13 |

```txt
| Type | Height | Width |
| --- | --- | --- |
| Alder | 12 | 13 |
```

Alder also appears in prose.
"""
    (corpus / "intake.md").write_text(source)
    server = RowHeaderServer(corpus)
    assert server.row_index == {}
    assert search(server) == search(TabularServer(corpus))


def test_invalid_open_and_call_limit(corpus):
    server = RowHeaderServer(corpus, max_calls=2)
    for args in ({}, {"citation": 3}, {"citation": []}, {"citation": "unknown"}, {"citation": "x", "extra": 1}):
        with pytest.raises(ValueError):
            server.call("open_row_citation", args)
    token = search(server)["rowCitations"]["intake.md"]["6"]
    server.call("open_row_citation", {"citation": token})
    with pytest.raises(ValueError, match="allowance"):
        server.call("open_row_citation", {"citation": token})


def test_markdown_receipts_skip_native_sidecars(corpus):
    maps = corpus.parent / "provenance"
    maps.mkdir()
    (maps / "intake.md.json.gz").write_bytes(b"")
    server = RowHeaderServer(corpus)
    assert "rowCitations" not in search(server)


def module_args(corpus):
    return [sys.executable, "-m", "fli_demo.row_header_citations_mcp", "--corpus", str(corpus)]


def test_mcp_and_terminal_show_row_tokens_and_reopen(corpus):
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "search_passages", "arguments": {"query": "Alder"}}},
    ]
    request = "".join(json.dumps({**m, "jsonrpc": "2.0"}) + "\n" for m in messages)
    rpc = subprocess.run(module_args(corpus), text=True, input=request, capture_output=True, check=True)
    init, tools, response = (json.loads(line)["result"] for line in rpc.stdout.splitlines())
    assert "row citation" in init["instructions"]
    assert "open_row_citation" in {tool["name"] for tool in tools["tools"]}
    data = response["structuredContent"]
    token = data["rowCitations"]["intake.md"]["6"]
    assert data["sources"] == search(TabularServer(corpus))["sources"]
    annotated = json.loads(response["content"][0]["text"])["sources"]
    assert annotated == annotated_sources(data)
    terminal = subprocess.check_output(module_args(corpus) + ["--search", "Alder"], text=True)
    assert f"[{token}] | Alder | 5 | 7 |" in terminal
    opened = subprocess.check_output(module_args(corpus) + ["--open", f"[{token}]"], text=True)
    assert "intake.md:L3-L3" in opened and "intake.md:L6-L6" in opened and "intake.md:L12" not in opened
