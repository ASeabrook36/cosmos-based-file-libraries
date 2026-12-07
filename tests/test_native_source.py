import datetime as dt
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from openpyxl import Workbook
from openpyxl.worksheet.table import Table

from fli_demo.native_source import import_library, load_map, locate
from fli_demo.native_source_audit import audit, split_cells


@pytest.fixture
def directories(tmp_path):
    source = tmp_path / "originals"
    source.mkdir()
    return source, tmp_path / "library"


def workbook(originals, rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    book.save(originals / "Book.xlsx")


def test_native_titleless_header_typed_cells_and_sparse_native_coordinates(directories):
    source, out = directories
    book = Workbook()
    sheet = book.active
    sheet.title = "ZIP"
    sheet.append(["ZIP", "Opened", "Text", "Flag"])
    sheet.append(["00419", dt.date(2025, 3, 4), " one | two\nthree\\n", False])
    sheet.append(["01122", dt.date(2025, 3, 5), " omitted", None])
    sheet.append([501, dt.datetime(2025, 3, 6, 12, 11), "  ", True])
    sheet["A4"].number_format = "00000"
    book.save(source / "Book.xlsx")
    import_library(source, out, {"Book.xlsx": {"ZIP": [4, 2]}})
    lines = (out / "corpus/Book.xlsx.md").read_text().splitlines()
    assert lines[0] == "| ZIP | Opened | Text | Flag |"
    assert split_cells(lines[2]) == ["00419", "2025-03-04", " one | two\nthree\\n", "FALSE"]
    assert split_cells(lines[3]) == ["00501", "2025-03-06T12:11:00", "  ", "TRUE"]
    m = load_map(out, "Book.xlsx.md")
    assert (m["availableRows"], m["selectedRows"], m["headerRow"]) == (3, 2, 1)
    assert m["numberNormalizations"]["A4"] == "501"
    assert locate(m, 2) == []
    assert locate(m, 4, column=1)[0]["range"] == "A4:A4"
    assert locate(m, 4, column=2)[0]["cellType"][0] == "d"
    assert [v["range"] for v in locate(m, 3, 4)] == ["A2:D2", "A4:D4"]
    assert audit(source, out)["snapshots"]["Book.xlsx.md"] == {
        "cells": 12,
        "availableDataRows": 3,
        "publishedDataRows": 2,
    }


def test_offset_title_structured_excel_table_styles_and_multiple_sheets(directories):
    source, out = directories
    w = Workbook()
    s = w.active
    s["B1"] = "Real printed title"
    s.merge_cells("B1:C1")
    s["B3"], s["C3"] = "Place", "Edition"
    s["B4"], s["C4"] = "North", "A"
    s["B5"], s["C5"] = "South", "B"
    s.column_dimensions["B"].hidden = True
    s["F4"] = " "
    s.add_table(Table(displayName="Named", ref="B3:C5"))
    w.create_sheet("Other").append(["Code", "Amount"])
    w["Other"].append(["Q", 4])
    w.save(source / "Book.xlsx")
    import_library(source, out)
    m = load_map(out, "Book.xlsx.sheet-1.md")
    assert m["tableDefinition"]["range"] == "B3:C5"
    assert m["outsideTableWhitespace"] == [["F4", " "]] and m["hiddenColumns"] == [[2, 2]]
    assert locate(m, 1)[0]["range"] == "B1:B1"
    assert locate(m, 5, 6)[0]["range"] == "B4:C5"
    assert len(audit(source, out)["snapshots"]) == 2
    with pytest.raises(FileExistsError):
        import_library(source, out)


def test_scan_past_understated_original_dimension(directories):
    source, out = directories
    workbook(source, [["Code", "Amount"], ["one", 1], ["two", 2]])
    file = source / "Book.xlsx"
    with ZipFile(file) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    part = "xl/worksheets/sheet1.xml"
    assert b"A1:B3" in parts[part]
    parts[part] = parts[part].replace(b"A1:B3", b"A1:A1", 1)
    with ZipFile(file, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    import_library(source, out)
    assert audit(source, out)["snapshots"]["Book.xlsx.md"]["publishedDataRows"] == 2


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        ([["Code", "Code"], ["A", 1]], "duplicate"),
        ([["Code", None, "Rate"], ["X", None, 1]], "sparse"),
        ([["Code", "Amount"], ["X", 1], ["second heading"]], "footer"),
        ([["Code", "Amount"], ["X", 1], [], ["Y", 3]], "blank row"),
        ([["Code", "Amount"], ["X", 1], ["Code", "Amount"], ["Y", 4]], "Repeated"),
        ([["Code", "Amount"], ["X", 1, "unlabeled note"]], "outside"),
        ([["Trial", "Locality"], ["Old", "North"], ["New", "South"]], "All-text table"),
        ([["Code", "Amount"], ["X", "=1+1"]], "formula"),
    ],
)
def test_reject_ambiguous_layout_or_missing_fidelity_atomically(directories, rows, error):
    source, out = directories
    workbook(source, rows)
    with pytest.raises(ValueError, match=error):
        import_library(source, out)
    assert not out.exists()


def test_unselected_or_unknown_source_never_passes_silently(directories):
    source, out = directories
    workbook(source, [["Place", "Rate"], ["first", 1], ["second", "=3"]])
    with pytest.raises(ValueError, match="formula"):
        import_library(source, out, {"Book.xlsx": {"Sheet": [2]}})
    workbook(source, [["Place", "Rate"], ["first", 1], ["second", 3]])
    for selection in ({"No.xlsx": {}}, {"Book.xlsx": {"No": [2]}}, {"Book.xlsx": {"Sheet": [1, 2]}}):
        with pytest.raises(ValueError):
            import_library(source, out, selection)
    (source / "other.txt").write_text("unsupported")
    with pytest.raises(ValueError, match="other.txt"):
        import_library(source, out)
    assert not out.exists()


@pytest.mark.parametrize("repeating", [True, False])
def test_word_outline_table_line_breaks_and_paragraph_coordinate(directories, repeating):
    source, out = directories
    d = Document()
    d.add_heading("Source heading", level=2)
    d.add_paragraph("The plain printed title")
    t = d.add_table(rows=3, cols=2)
    if repeating:
        for row in t.rows[:2]:
            row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for r, line in zip(t.rows, [("Tier", "Fee"), ("12", "$9.00"), ("13", "$12")], strict=True):
        for c, text in zip(r.cells, line, strict=True):
            c.text = text
    t.cell(0, 1).add_paragraph("per day")
    d.save(source / "Doc.docx")
    import_library(source, out)
    lines = (out / "corpus/Doc.docx.md").read_text().splitlines()
    m = load_map(out, "Doc.docx.md")
    assert lines[0] == "## Source heading"
    assert "The plain printed title" in lines
    header = next(i for i, line in enumerate(lines, 1) if line.startswith("| Tier"))
    assert split_cells(lines[header - 1]) == ["Tier", "Fee\nper day"]
    address = locate(m, header, column=2)[0]
    assert address["table"] == address["row"] == 1
    assert address["cells"] == [{"column": 2, "paragraphs": [4, 5], "lengths": [3, 7]}]
    assert audit(source, out)["snapshots"]["Doc.docx.md"]["cells"] == 6


def test_word_unmarked_text_and_merged_table_cells_rejected(directories):
    source, out = directories
    d = Document()
    t = d.add_table(rows=2, cols=2)
    for r, vals in zip(t.rows, [("Kind", "Name"), ("one", "two")], strict=True):
        for c, v in zip(r.cells, vals, strict=True):
            c.text = v
    d.save(source / "Doc.docx")
    with pytest.raises(ValueError, match="Ambiguous first row"):
        import_library(source, out)
    t.cell(1, 0).merge(t.cell(1, 1))
    d.save(source / "Doc.docx")
    with pytest.raises(ValueError, match="flat grid"):
        import_library(source, out)


def test_original_or_snapshot_tamper_detected(directories):
    source, out = directories
    workbook(source, [["A", "B"], ["x", 1]])
    import_library(source, out)
    f = out / "corpus/Book.xlsx.md"
    f.write_text(f.read_text().replace("| x | 1 |", "| x | 8 |"))
    with pytest.raises(ValueError, match="Snapshot changed"):
        audit(source, out)
    workbook(source, [["A", "B"], ["x", 2]])
    with pytest.raises(ValueError, match="Original bytes changed"):
        audit(source, out)


def test_preserve_separate_publication_and_effective_rows_without_assigning_precedence(directories):
    source, out = directories
    workbook(
        source,
        [
            ["Visitors schedule"],
            ["Published on March 12, 2026"],
            ["Effective date", dt.date(2026, 6, 1)],
            ["Zone", "Amount"],
            ["West", 18],
        ],
    )
    import_library(source, out)
    mapping = load_map(out, "Book.xlsx.md")
    lines = (out / "corpus/Book.xlsx.md").read_text().splitlines()
    assert lines[0] == "# Visitors schedule"
    assert lines[2] == "| Published on March 12, 2026 |"
    assert lines[4] == "| Effective date | 2026-06-01 |"
    assert mapping["headerRow"] == 4
    assert locate(mapping, 3)[0]["role"] == "context"
    assert locate(mapping, 5, column=2)[0]["range"] == "B3:B3"
    assert audit(source, out)["snapshots"]["Book.xlsx.md"]["cells"] == 8


def test_standalone_date_preamble_is_preserved_without_creating_a_title(directories):
    source, out = directories
    workbook(source, [["As of 2026-06-01"], ["Name", "Rate"], ["West", 2]])
    import_library(source, out)
    lines = (out / "corpus/Book.xlsx.md").read_text().splitlines()
    assert lines[0] == "| As of 2026-06-01 |" and not any(v.startswith("#") for v in lines)
    assert audit(source, out)["snapshots"]["Book.xlsx.md"]["cells"] == 5
