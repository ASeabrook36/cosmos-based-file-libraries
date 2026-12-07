"""Original Office evidence must survive the MCP round trip and refuse ambiguous or revised layouts."""

import json
import shutil
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook

from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer

PUBLIC = Path(__file__).resolve().parents[1] / "demo/table_citation_lab/native/originals"


def tool(server, name, args):
    if not server.ready:
        server.handle(
            {
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
            }
        )
        server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    reply = server.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    )["result"]
    assert not reply.get("isError"), reply
    return reply


def sample_book(path, *, duplicate=False, hole=False):
    book = Workbook()
    ws = book.active
    ws.title = "Releases"
    ws["A1"] = "row headers in column A and column headers in rows 3 through 4"
    ws["A2"] = "Printed allowance"
    ws.merge_cells("A2:E2")
    for ref, value in {
        "A3": "Route",
        "B3": "2024",
        "D3": "2024" if duplicate else "2025",
        "B4": "Rate (USD)",
        "C4": "Minutes",
        "D4": "Rate (USD)",
        "A5": "Vale",
        "B5": 37,
        "C5": 40,
        "D5": 57,
        "E5": 60,
    }.items():
        ws[ref] = value
    if not hole:
        ws["E4"] = "Minutes"
    for cells in ("A3:A4", "B3:C3", "D3:E3"):
        ws.merge_cells(cells)
    book.save(path)


def publish(tmp_path, fixture=None):
    src = tmp_path / "originals"
    src.mkdir()
    if fixture is None:
        for f in PUBLIC.iterdir():
            shutil.copyfile(f, src / f.name)
    else:
        fixture(src)
    out = tmp_path / "index"
    build(src, out)
    return src, out / "corpus"


def open_labeled(server, query, doc, line):
    reply = tool(server, "search_passages", {"query": query})
    packet = reply["structuredContent"]
    alias = packet["rowCitations"][doc][str(line)]
    assert f"[{alias}]" in reply["content"][0]["text"]
    bind = tool(server, "bind_answer_citations", {"answer": f"See [{alias}]."})["structuredContent"]
    opened = tool(server, "open_row_citation", {"citation": alias, "binding": bind})["structuredContent"]
    return opened, alias, bind


def test_public_word_retains_table_ordinal_positions_and_multiline_header(tmp_path):
    src, corpus = publish(tmp_path)
    server = NativeTableCitationServer(corpus, src)
    try:
        opened, alias, bind = open_labeled(server, "M&IE $74 lunch", "breakdown.docx.md", 8)
        native = opened["native"]
        assert native["table"] == 1 and native["physicalRow"] == 3
        assert native["headerCells"][4] == {"address": "T1:R1C5", "text": "Incidental\nExpenses"}
        assert native["dataCells"][2] == {"address": "T1:R3C3", "text": "$20"}
        assert len(native["headerCells"]) == len(native["dataCells"]) == len(native["columnHeaderPaths"]) == 6
        assert [s["start_line"] for s in opened["sources"]] == [5, 8]
        assert opened["citation"] in bind["canonicalAnswer"] and alias in bind["citations"]
        with pytest.raises(ValueError, match="saved answer binding"):
            server.call("open_row_citation", {"citation": alias})
        with pytest.raises(ValueError, match="changed"):
            server.call("open_row_citation", {"citation": alias, "binding": {**bind, "answer": "Other answer."}})
    finally:
        server.close()


def test_flat_excel_preserves_offset_and_archive_reopening_in_relocated_library(tmp_path):
    def offset(src):
        book = Workbook()
        sheet = book.active
        sheet.title = "North"
        for address, item in {
            "C2": "Allowance revision",
            "C5": "Region",
            "D5": "Cap (USD)",
            "C6": "Panther",
            "D6": 51,
            "C7": "Bonita",
            "D7": 40,
        }.items():
            sheet[address] = item
        book.save(src / "caps.xlsx")

    src, corpus = publish(tmp_path, offset)
    server = NativeTableCitationServer(corpus, src, library_id="west")
    try:
        token = next(t for t, r in server.bindings.items() if r.physical_row == 7)
        row = server.bindings[token]
        opened, alias, bind = open_labeled(server, "Bonita Cap", row.document, row.line)
        assert opened["native"]["sheet"] == "North"
        assert opened["native"]["headerCells"] == [
            {"address": "C5", "text": "Region"},
            {"address": "D5", "text": "Cap (USD)"},
        ]
        assert opened["native"]["dataCells"] == [{"address": "C7", "text": "Bonita"}, {"address": "D7", "text": "40"}]
        clone = tmp_path / "moved"
        shutil.copytree(src, clone)
        (clone / "unrelated.md").write_text("# R1\n\nUnrelated body.\n")
        next_index = tmp_path / "new"
        build(clone, next_index)
        for lib in ("west", "east"):
            other = NativeTableCitationServer(next_index / "corpus", clone, library_id=lib)
            try:
                if lib == "west":
                    assert other.call("open_row_citation", {"citation": alias, "binding": bind}) == opened
                else:
                    with pytest.raises(ValueError, match="Unknown"):
                        other.call("open_row_citation", {"citation": token})
            finally:
                other.close()
        (src / "caps.xlsx").write_bytes(b"revised")
        with pytest.raises(ValueError, match="revision changed"):
            server.call("open_row_citation", {"citation": token})
    finally:
        server.close()


@pytest.mark.parametrize("variant", ["complete", "duplicate", "hole"])
def test_declared_merge_checks_full_unique_path_or_withholds_label(tmp_path, variant):
    src, corpus = publish(
        tmp_path, lambda src: sample_book(src / "a.xlsx", duplicate=variant == "duplicate", hole=variant == "hole")
    )
    server = NativeTableCitationServer(corpus, src)
    try:
        packet = server.call("search_passages", {"query": "Vale printed allowance"})
        assert any("Vale" in s["text"] for s in packet["sources"])
        if variant != "complete":
            assert not server.bindings and "rowCitations" not in packet
        else:
            opened, _, _ = open_labeled(server, "Vale printed allowance", "a.xlsx.md", 5)
            native = opened["native"]
            assert native["columnHeaderPaths"][3:] == [["D3:E3", "D4"], ["D3:E3", "E4"]]
            assert native["columnHeaderPaths"][1] == ["B3:C3", "B4"]
            assert [x["text"] for x in native["dataCells"]] == ["Vale", "37", "40", "57", "60"]
    finally:
        server.close()


def test_same_caption_and_row_values_do_not_cross_word_tables(tmp_path):
    def word(src):
        doc = Document()
        for year, value in ((2024, "25"), (2025, "92")):
            doc.add_heading(f"{year} allowance", level=1)
            doc.add_paragraph("Local schedule")
            table = doc.add_table(rows=3, cols=2)
            for row, data in zip(table.rows, (("Region", "Cap (USD)"), ("West", value), ("East", "31")), strict=True):
                for cell, text in zip(row.cells, data, strict=True):
                    cell.text = text
        doc.save(src / "allowance.docx")

    src, corpus = publish(tmp_path, word)
    s = NativeTableCitationServer(corpus, src)
    try:
        values = {}
        for token, row in s.bindings.items():
            if row.physical_row == 2:
                native = s.call("open_row_citation", {"citation": token})["native"]
                values[row.section] = (native["dataCells"][1]["text"], native["columnHeaderPaths"][1])
        assert values == {1: ("25", ["T1:R1C2"]), 2: ("92", ["T2:R1C2"])}
    finally:
        s.close()


def test_changed_native_sidecar_rejected_before_any_answer(tmp_path):
    src, corpus = publish(tmp_path, lambda src: sample_book(src / "a.xlsx"))
    mapping = corpus.parent / "provenance/a.xlsx.md.grid.json"
    data = json.loads(mapping.read_bytes())
    data["columnPaths"]["D"] = data["columnPaths"]["B"]
    mapping.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="map changed"):
        NativeTableCitationServer(corpus, src)


def test_sparse_aliases_honor_multi_value_matches_and_drop_boundary_ties():
    from fli_demo.native_table_citations_sparse import score_rows

    rows = {
        ("a", 2): ["A", "Shop X", "2025-03-01", "175", "-1.75"],
        ("a", 3): ["B", "Shop X", "2025-04-01", "155", "-5.0"],
        ("a", 4): ["C", "Other", "2025-03-01", "100", "-6.0"],
    }
    assert ("a", 2) in score_rows("Shop X, 175 and -1.75", rows)
    assert ("a", 3) not in score_rows("A row with 175 and -1.75?", rows)
    tied = {("a", n): [str(n), "Morrow", "24"] for n in range(20, 25)}
    assert not score_rows("Schedule for Morrow", tied)
    assert score_rows("Schedule for Morrow entry 21", tied) == {("a", 21)}
    assert not score_rows("borrow or marrow", tied)


def test_sparse_without_a_question_anchor_retains_all_original_excerpts(tmp_path):
    from fli_demo.native_table_citations_sparse import SparseNativeTableCitationServer

    src, corpus = publish(tmp_path, lambda src: sample_book(src / "a.xlsx"))
    current = NativeTableCitationServer(corpus, src)
    sparse = SparseNativeTableCitationServer(corpus, src)
    try:
        query = {"query": "Printed allowance"}
        rich = current.call("search_passages", query)
        thin = sparse.call("search_passages", query)
        assert rich["rowCitations"]
        assert {k: v for k, v in rich.items() if k != "rowCitations"} == thin
        assert not sparse.citation_aliases.issued
        anchored = tool(sparse, "search_passages", {"query": "Vale allowance"})["structuredContent"]
        assert len(anchored["rowCitations"]["a.xlsx.md"]) == 1
    finally:
        sparse.close()
        current.close()
