import json

import pytest
from openpyxl import Workbook

from fli_demo.precise_worksheet_dates_mcp import PreciseWorksheetLibrary, applies, collect
from fli_demo.worksheet_grid import project
from fli_demo.worksheet_grid_mcp import WorksheetLibrary


def hints(needle, headers):
    query = collect(needle, header=False)
    return [h for h in headers if any(applies(q, p) for q in query for p in collect(h, header=True))]


@pytest.mark.parametrize(
    ("query", "headers", "expected"),
    [
        ("on 15 March 2024", ["Walks as of March 15 / 2024", "Walks as of March 16 / 2024", "Count 2024"], [0]),
        ("on March 2024", ["Walks as of March 15 / 2024", "Walks as of April 15 / 2024", "Count 2024"], [0]),
        ("on March 1, 2024", ["Count March 2024", "Count March 1, 2024", "Count March 2, 2024"], [1]),
        ("on 2024-02-29", ["Count February 29, 2024", "Count February 2024"], [0]),
        ("on 2023-02-29", ["Count February 28, 2023", "Count 2023"], []),
        (
            "March 1, 2023 to September 15, 2024",
            [
                "March 1, 2023 through September 15, 2024",
                "March 2, 2023 through September 15, 2024",
                "March 1, 2023 through September 16, 2024",
                "September 15, 2024",
            ],
            [0],
        ),
        (
            "between October 10 and 14 April 2024",
            ["10 October 2023 to April 14, 2024", "October 10, 2024 to April 14, 2025"],
            [0],
        ),
        ("from March 1–15, 2024", ["2024-03-01 through 2024-03-15", "March 15, 2024"], [0]),
        (
            "for the year ending 29 February 2024",
            ["March 1, 2023 to February 29, 2024", "February 1, 2023 through February 29, 2024", "February 29, 2024"],
            [0],
        ),
        ("twelve months ended March 2024", ["April 2023 to March 2024", "April 2023 to March 2025"], [0]),
        (
            "In the year ending May 4, 2023, and since August 2020",
            [
                "August 3, 2020 to May 4, 2023",
                "May 4, 2022 to May 4, 2023",
                "May 5, 2023",
                "August 3, 2020 to May 5, 2023",
            ],
            [0, 1],
        ),
        ("from April 2024 through June 2024", ["April 2024 to June 2024", "April 2023 to June 2024", "June 2024"], [0]),
        ("on July 1, 2023", ["May 1, 2023 / July 1, 2023", "As of July 1 2023", "Published July 1, 2023"], [1]),
        ("the 2023 edition", ["July 1, 2023", "2023"], []),
        ("published on April 12, 2024", ["April 12, 2024", "2024"], []),
        ("ticket 2022", ["2022", "April 2022"], []),
        ("before January 2024", ["2024", "January 2024"], []),
        ("during Q2 2024", ["May 1, 2024", "2024"], []),
        ("03/04/2024", ["March 4, 2024", "April 3, 2024"], []),
    ],
)
def test_literal_dates_do_not_cross_precision_or_periods(query, headers, expected):
    assert hints(query, headers) == [headers[i] for i in expected]


@pytest.fixture
def library(tmp_path):
    for sub in ("originals", "corpus", "provenance"):
        (tmp_path / sub).mkdir()
    for ed in (2024, 2025):
        b = Workbook()
        w = b.active
        w.title = "Ledger"
        w.merge_cells("A1:I1")
        w["A1"] = "Table with row headers in column A and column headers in rows 3 through 4."
        w.merge_cells("A2:I2")
        w["A2"] = f"Gallery Ledger: Edition {ed}"
        w.merge_cells("A3:A4")
        w["A3"] = "Site"
        w.merge_cells("B3:C3")
        w["B3"] = "Admissions as of March 10"
        w["B4"] = "2023"
        w["C4"] = "2024"
        w["D3"] = "Admissions as of March 15"
        w["D4"] = "2024"
        w.merge_cells("E3:F3")
        w["E3"] = "Change, March 15, 2023 through March 15, 2024"
        w["E4"] = "Tickets"
        w["F4"] = "Percent"
        w["G3"] = "Change, December 8, 2020 through March 15, 2024"
        w["G4"] = "Tickets"
        w["H3"] = "Change, December 8, 2020 through September 2, 2024"
        w["H4"] = "Tickets"
        w["I3"] = "As of April 1, 2024"  # I4 is an unlabeled missing physical layer.
        w.append(["Arcade", 9, 12, 17, 8, 1, 23, 32, 45])
        w.merge_cells("A6:I6")
        w["A6"] = f"Release Date: January {ed + 1}"
        p = tmp_path / "originals" / f"ledger-{ed}.xlsx"
        b.save(p)
        b.close()
        source, g = project(p)
        name = p.name + ".md"
        (tmp_path / "corpus" / name).write_text(source)
        (tmp_path / "provenance" / (name + ".grid.json")).write_text(json.dumps(g))
    return WorksheetLibrary(tmp_path / "corpus", "grid_paths"), PreciseWorksheetLibrary(tmp_path / "corpus")


def registered(library, query):
    base, reader = library
    original = base.search(query)
    actual = reader.search(query)
    clean = [{k: v for k, v in s.items() if k != "valuesUnderRequestedDates"} for s in actual["sources"]]
    assert clean == original["sources"]
    return {(s["document"], item["cell"]) for s in actual["sources"] for item in s.get("valuesUnderRequestedDates", [])}


def test_native_complete_header_selection_and_publication_scope(library):
    assert registered(library, "In edition 2025 give Arcade's admissions on March 15, 2024.") == {
        ("ledger-2025.xlsx.md", "D5")
    }
    assert registered(library, "For the file published in January 2025 give Arcade's March 10, 2023 count.") == {
        ("ledger-2024.xlsx.md", "B5")
    }
    assert not registered(library, "For the file published in July 2025 give Arcade's March 10, 2023 count.")
    assert not registered(library, "Give Arcade's April 1, 2024 value.")
    assert not registered(library, "What is Arcade's March 2024 value?")
    assert not registered(library, "Give Arcade's changes since December 2020.")
    assert registered(
        library,
        "For edition 2024 give Arcade's changes over the year ending March 15, 2024 "
        "and over the full period from December 2020.",
    ) == {("ledger-2024.xlsx.md", "E5"), ("ledger-2024.xlsx.md", "F5"), ("ledger-2024.xlsx.md", "G5")}


def test_total_caps_return_entire_unmodified_response(library, monkeypatch):
    q = "Give Arcade's change from December 2020 through March 15, 2024."
    assert len(registered(library, q)) == 2
    monkeypatch.setattr("fli_demo.precise_worksheet_dates_mcp.MAX_BOUND_CELLS", 1)
    assert not registered(library, q)
    monkeypatch.setattr("fli_demo.precise_worksheet_dates_mcp.MAX_BOUND_CELLS", 32)
    monkeypatch.setattr("fli_demo.precise_worksheet_dates_mcp.MAX_ADDITION_BYTES", 10)
    assert not registered(library, q)
