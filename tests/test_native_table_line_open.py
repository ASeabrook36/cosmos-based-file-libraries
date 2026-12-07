import pytest
from docx import Document

from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer
from fli_demo.native_table_line_open import NativeTableLineOpener


def test_lines_open_physical_word_evidence_only_when_seen(tmp_path):
    src = tmp_path / "office"
    src.mkdir()
    word = Document()
    word.add_heading("Charges", 0)
    t = word.add_table(rows=3, cols=2)
    for row, values in zip(t.rows, [("Month", "Fee (EUR)"), ("March", "14"), ("April", "11")], strict=True):
        for cell, val in zip(row.cells, values, strict=True):
            cell.text = val
    path = src / "rates.docx"
    word.save(path)
    out = tmp_path / "index"
    build(src, out)
    server = NativeTableCitationServer(out / "corpus", src, library_id="library")
    try:
        ui = NativeTableLineOpener(server)
        doc, n = sorted(server.row_index)[0]
        original = server.bindings[server.row_index[doc, n]]
        h = original.headers[0]
        srcs = [server.owners[doc, v].evidence(v, v) for v in (h, n)]
        base = f"March costs 14 EUR [{doc}:L{n}]."
        saved = ui.bind(base, srcs)
        assert saved["answer"] == base
        (opened,) = ui.open(saved["links"][0])
        assert opened["native"]["headerCells"][1]["text"] == "Fee (EUR)"
        assert opened["native"]["dataCells"][1]["text"] == "14"
        assert not ui.bind(base, srcs[1:])["links"]
        assert not ui.bind(f"See [{doc}:L{n}-L{n + 1}].", srcs)["links"]
        assert not ui.bind("See B2.", srcs)["links"]
        word.add_paragraph("Changed")
        word.save(path)
        with pytest.raises(ValueError, match="changed"):
            ui.open(saved["links"][0])
    finally:
        server.close()
