import json

import pytest
from openpyxl import Workbook

from fli_demo.worksheet_grid import project
from fli_demo.worksheet_grid_mcp import WorksheetLibrary


def make_grid(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Stock"
    sheet.append(["row headers in column A and column headers in rows 3 through 4"])
    sheet.append(["Published inventory"])
    sheet.append(["Branch", "Before", None, "After"])
    sheet.append([None, "Count", "Weight", "Count", "Weight"])
    sheet.append(["York", 3, 8, 4, 9])
    sheet.append(["New York", 6, 17, 7, 20])
    sheet.append(["Release Date: January 2026"])
    for span in ["A1:E1", "A2:E2", "A3:A4", "B3:C3", "D3:E3", "A7:E7"]:
        sheet.merge_cells(span)
    path = tmp_path / "stock.xlsx"
    book.save(path)
    text, profile = project(path)
    corpus, maps = tmp_path / "corpus", tmp_path / "provenance"
    corpus.mkdir()
    maps.mkdir()
    (corpus / "stock.xlsx.md").write_text(text)
    meta = maps / "stock.xlsx.md.grid.json"
    meta.write_text(json.dumps(profile))
    return corpus, meta, profile


def test_native_merged_parent_and_row_key(tmp_path):
    corpus, _, profile = make_grid(tmp_path)
    assert profile["columnPaths"]["C"] == ["B3:C3", "C4"]
    assert profile["columnPaths"]["D"] == ["D3:E3", "D4"]
    assert profile["titleRows"] == [2] and profile["dateRows"] == [7]
    lib = WorksheetLibrary(corpus, "grid_paths")
    packet = lib.search("Give after weight for New York")
    assert "New York" in packet["sources"][0]["text"] and 'York"' not in packet["sources"][0]["text"].replace(
        "New York", ""
    )
    metadata = next(s for s in packet["sources"] if "columnPaths" in s)
    assert metadata["columnPaths"]["E"] == ["After", "Weight"]
    assert metadata["columnPaths"]["C"] == ["Before", "Weight"]
    del metadata["columnPaths"]
    assert packet == WorksheetLibrary(corpus, "grid_rows").search("Give after weight for New York")
    both = lib.search("York and New York")["sources"][0]
    assert (both["start_line"], both["end_line"]) == (5, 6)


def test_refuses_stale_source_or_out_of_column_header(tmp_path):
    corpus, meta, profile = make_grid(tmp_path)
    profile["columnPaths"]["E"] = ["B3:C3"]
    meta.write_text(json.dumps(profile))
    with pytest.raises(ValueError, match="unrelated"):
        WorksheetLibrary(corpus, "grid_rows")
    source = corpus / "stock.xlsx.md"
    source.write_text(source.read_text() + "changed\n")
    with pytest.raises(ValueError, match="Stale"):
        WorksheetLibrary(corpus, "grid_rows")


def test_explicit_header_shape_and_ambiguous_inputs(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.append(["ID", "Prior", None])
    sheet.append([None, "Count", "Rate"])
    sheet.append(["A01", 0, 4])
    sheet.merge_cells("B1:C1")
    file = tmp_path / "explicit.xlsx"
    book.save(file)
    with pytest.raises(ValueError, match="Supply the native"):
        project(file)
    _, meta = project(file, header_rows=(1, 2), key_column="A")
    assert meta["columnPaths"]["B"] == ["B1:C1", "B2"]
    assert meta["titleRows"] == [] and meta["dateRows"] == []
    sheet.merge_cells("A2:A3")
    book.save(file)
    # An empty merged cell adds no source label. A printed merged label may not cross the table band.
    sheet["A2"] = "Group"
    book.save(file)
    with pytest.raises(ValueError, match="crosses"):
        project(file, header_rows=(1, 2), key_column="A")
