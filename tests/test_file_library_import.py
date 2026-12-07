import json
import shutil

import pytest
from docx import Document
from openpyxl import Workbook

from fli_demo.file_library_import import build, verify
from fli_demo.file_library_mcp import FileLibraryServer


def test_mixed_native_and_text_roundtrip(tmp_path):
    src, out = tmp_path / "src", tmp_path / "published"
    src.mkdir()
    (src / "memo.md").write_bytes(b"# Meeting\r\n\r\nA reed label.\r\n")
    doc = Document()
    doc.add_heading("Travel procedure", level=1)
    doc.add_paragraph("Keep the receipt for review.")
    doc.save(src / "Policy notes.docx")
    book = Workbook()
    sheet = book.active
    sheet.append(["SKU", "Weight"])
    sheet.append(["P-004", 2])
    book.save(src / "parts.xlsx")
    (src / "parts.xlsx.md").write_text("# Independent note\n")
    from pathlib import Path

    census = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/census/originals/census25-chg.xlsx"
    shutil.copyfile(census, src / census.name)
    result = build(src, out)
    assert len(result["snapshots"]) == len(result["originals"]) == 5
    assert result == verify(src, out)
    assert (out / "corpus/memo.md").read_bytes() == (src / "memo.md").read_bytes()
    assert (
        "lookup_rows" in FileLibraryServer(out / "corpus").tools
        and "search_worksheet" in FileLibraryServer(out / "corpus").tools
    )
    assert "Policy%20notes.docx.md" in result["snapshots"]
    assert sum(v["kind"] == "merged-worksheet" for v in result["snapshots"].values()) == 1
    with pytest.raises(ValueError, match="new output"):
        build(src, out)
    meta = out / "provenance/census25-chg.xlsx.md.grid.json"
    meta.write_text(json.dumps({}))
    with pytest.raises(ValueError, match="map changed"):
        verify(src, out)


def test_failures_never_publish_partial_library(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "text.md").write_text("# Good source\n")
    (src / "broken.xlsx").write_bytes(b"no native workbook")
    with pytest.raises(ValueError, match="broken.xlsx"):
        build(src, out)
    assert not out.exists()
    (src / "other.txt").write_text("unsupported")
    with pytest.raises(ValueError, match="other.txt"):
        build(src, out)
