from datetime import date

import pytest
from openpyxl import Workbook

from fli_demo.workbook_source import snapshot


@pytest.fixture
def workbook(tmp_path):
    b = Workbook()
    ws = b.active
    ws.title = "Ledger"
    ws["C2"] = "Edition α"
    ws.append([])  # coordinates below also cover a non-A1 table.
    for col, value in zip("CDEF", ("Item", "Since", "Enabled", "Notes"), strict=True):
        ws[f"{col}5"] = value
    ws["C6"] = "comma, | pipe"
    ws["D6"] = date(2020, 2, 29)
    ws["E6"] = True
    ws["F6"] = "ends\\"
    ws["C8"] = "untouched last row"
    ws["C9"] = "=SUM(2,3)"
    ws["C10"] = "two\nlines"
    path = tmp_path / "source.xlsx"
    b.save(path)
    return path


def test_native_coordinates_title_labels_blank_and_typed_cells(workbook):
    text, origin = snapshot(workbook, "Ledger", "C2", "C5:F8")
    assert origin["data"] == {
        "firstLine": 5,
        "lastLine": 7,
        "firstRow": 6,
        "lastRow": 8,
        "firstColumn": "C",
        "lastColumn": "F",
    }
    lines = text.splitlines()
    assert lines[0] == "# Edition α"
    assert lines[2] == "| Item | Since | Enabled | Notes |"
    assert lines[4] == r"| comma, \| pipe | 2020-02-29 | TRUE | ends\\ |"
    assert lines[5] == "|  |  |  |  |"
    assert lines[6] == "| untouched last row |  |  |  |"


@pytest.mark.parametrize(
    "title,rect,reason",
    [("A1", "C5:F8", "title"), ("C2", "B5:F8", "label"), ("C2", "C5:F18", "beyond"), ("C2", "C5:F9", "formula")],
)
def test_reject_untraceable_workbooks(workbook, title, rect, reason):
    with pytest.raises(ValueError, match=reason):
        snapshot(workbook, "Ledger", title, rect)
