from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from fli_demo.native_source import sha
from fli_demo.table_intake import TableIntake

ORIGINALS = Path(__file__).resolve().parents[1] / "demo/table_citation_lab/intake/originals"


def workbook():
    b = Workbook()
    s = b.active
    s.title = "Data"
    s["C4"] = "Object"
    s["D4"] = "Reading (mm)"
    s["C5"] = "raw"
    s["D5"] = 4
    b.create_sheet("Spare")
    return b


def test_certified_blank_and_displaced_data_addresses(tmp_path):
    p = tmp_path / "book.xlsx"
    workbook().save(p)
    t = TableIntake(p)
    assert [(x["sheet"], x["role"]) for x in t.inventory()["sheets"]] == [
        ("Data", "flat_table"),
        ("Spare", "verified_blank"),
    ]
    expected = sha(p.read_bytes())
    ans = t.open_cell("Data", "D5", expected_sha256=expected)
    assert ans["header"]["address"] == "D4" and ans["header"]["text"] == "Reading (mm)"
    assert ans["cell"]["address"] == "D5" and ans["cell"]["text"] == "4"
    for sheet, address in [("Data", "A2"), ("Data", "D4"), ("Spare", "A1"), ("Data", "D6")]:
        with pytest.raises(ValueError):
            t.open_cell(sheet, address, expected_sha256=expected)
    b = workbook()
    b.active["D5"] = 8
    b.save(p)
    with pytest.raises(ValueError, match="revision"):
        t.open_cell("Data", "D5", expected_sha256=expected)


@pytest.mark.parametrize(
    "feature",
    [
        "chart",
        "comment",
        "style",
        "formula",
        "merge",
        "validation",
        "conditional",
        "print_title",
        "name",
        "link",
        "footer",
    ],
)
def test_empty_looking_sheet_with_features_is_rejected(tmp_path, feature):
    p = tmp_path / "book.xlsx"
    b = workbook()
    s = b["Spare"]
    if feature == "chart":
        chart = BarChart()
        chart.add_data(Reference(b.active, min_col=4, min_row=4, max_row=5))
        s.add_chart(chart, "A1")
    elif feature == "comment":
        s["A1"].comment = Comment("Read this", "Publisher")
    elif feature == "style":
        s["A1"].font = Font(bold=True)
    elif feature == "formula":
        s["A1"] = '=""'
    elif feature == "merge":
        s.merge_cells("A1:C1")
    elif feature == "validation":
        rule = DataValidation(type="list", formula1='"A,B"')
        rule.add("A1")
        s.add_data_validation(rule)
    elif feature == "conditional":
        s.conditional_formatting.add("A1", CellIsRule(operator="greaterThan", formula=["1"]))
    elif feature == "print_title":
        s.print_title_rows = "1:3"
    elif feature == "name":
        b.defined_names.add(DefinedName("SurveySlot", attr_text="'Spare'!$B$2"))
    elif feature == "link":
        s["A1"].hyperlink = "https://example.invalid/report"
    else:
        s.oddFooter.center.text = "Confidential"
    b.save(p)
    with pytest.raises(ValueError):
        TableIntake(p)


def test_real_unmodified_workbooks():
    t = TableIntake(ORIGINALS / "ENB2012_data.xlsx")
    assert t.digest == "0089fcffc1415e41e2ff63730cca5280efe54fc43d722dfde1b0aaa808e35dc4"
    assert [x["role"] for x in t.sheets] == ["flat_table", "verified_blank", "verified_blank"]
    assert t.sheets[0]["dataRows"] == 768
    result = t.open_cell("Φύλλο1", "I2", expected_sha256=t.digest)
    assert (result["header"]["text"], result["cell"]["text"]) == ("Y1", "15.55")
    rounded = t.open_cell("Φύλλο1", "I13", expected_sha256=t.digest)["cell"]
    assert rounded["text"] == "18.31" and rounded["ooxmlScalar"] == "18.309999999999999"
    with pytest.raises(ValueError, match="Unsupported workbook part"):
        TableIntake(ORIGINALS / "Immunotherapy.xlsx")
