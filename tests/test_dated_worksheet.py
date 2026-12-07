from pathlib import Path

import pytest
from openpyxl import load_workbook

from fli_demo.dated_worksheet_mcp import DatedWorksheetLibrary
from fli_demo.worksheet_grid_mcp import WorksheetLibrary

LIB = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/census"


@pytest.fixture(scope="module")
def readers():
    return WorksheetLibrary(LIB / "corpus", "grid_paths"), DatedWorksheetLibrary(LIB / "corpus")


def test_binds_actual_year_and_preserves_every_original_passage(readers):
    original, dated = readers
    q = "In Vintage 2024, what population did New Hampshire have on July 1, 2021?"
    packet = dated.search(q)
    plain = original.search(q)
    stripped = [{k: v for k, v in s.items() if k != "valuesUnderNamedYears"} for s in packet["sources"]]
    assert stripped == plain["sources"]
    changed = []
    for src in packet["sources"]:
        for value in src.get("valuesUnderNamedYears", []):
            assert value["rowLabel"].strip(".") == "New Hampshire"
            assert "2021" in " ".join(value["printedHeaders"]) and "2024" not in " ".join(value["printedHeaders"])
            grid = dated.grids[src["document"]]
            book = load_workbook(LIB / "originals" / grid["workbook"], read_only=True)
            try:
                sheet = book[grid["worksheet"]]
                assert str(sheet[value["cell"]].value) == value["value"]
                assert [str(sheet[a.split(":")[0]].value) for a in value["headerCells"]] == value["printedHeaders"]
            finally:
                book.close()
            changed.append(value)
    assert changed


@pytest.mark.parametrize(
    "question",
    [
        "What does the 2024 edition say about New Hampshire?",
        "How many residents did an unlisted island have in 2021?",
        "Compare New Hampshire in Vintage 2024 and edition 2025.",
        "Does New Hampshire have an estimate for 1968?",
        "Does the 2025 CHG workbook show New Hampshire?",
        "What is the New Hampshire amount for invoice 2021?",
        "How many New Hampshire residents paid $2021?",
        "Use the current New Hampshire row, excluding 2021.",
    ],
)
def test_unmatched_scope_keeps_identical_packet(readers, question):
    original, dated = readers
    assert dated.search(question) == original.search(question)


def test_partial_intervals_are_never_promoted_and_size_limit_preserves_whole_source_packet(readers, monkeypatch):
    original, dated = readers
    q = "What did California show in July 2025?"
    for s in dated.search(q)["sources"]:
        for value in s.get("valuesUnderNamedYears", []):
            assert "2024" not in " ".join(value["printedHeaders"])
    monkeypatch.setattr("fli_demo.dated_worksheet_mcp.MAX_BOUND_CELLS", 1)
    assert dated.search(q) == original.search(q)
