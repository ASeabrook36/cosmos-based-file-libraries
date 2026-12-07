from datetime import date

import pytest

from fli_demo.source_context_mcp import ContextLibrary
from fli_demo.table_search import fiscal_years, in_period, month_day
from fli_demo.table_search_mcp import TableLibrary


@pytest.fixture
def tables(tmp_path):
    for year in (2024, 2025):
        rows = [
            f"# Inventory, FY{year} – effective October 1, {year - 1}",
            "",
            "| Site | Region | Label | Begin | End | Fee |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        rows.extend(f"| Depot {n} | R{n} | Shelf {n} | October 1 | September 30 | 9 |" for n in range(130))
        rows.extend(
            [
                "| Sunbeam | NW | Root |  |  | 79 |",  # Exact requested site plus region.
                "| Pelican | SE | Sunbeam | January 1 | May 31 | 524 |",
                "| Pelican | SE | Sunbeam | June 1 | December 31 | 184 |",
                "| 00749 | NE | Fork |  |  | 353 |",
                "| 749 | NE | Fork |  |  | 99 |",
            ]
        )
        # A code column has an explicit heading and its leading zeroes remain part of the key.
        rows[2] = rows[2].replace("Site", "Site code")
        (tmp_path / f"edition-{year}.md").write_text("\n".join(rows) + "\n")
    return tmp_path


def test_two_cell_identity_beats_season_and_name_in_other_column(tables):
    lib = TableLibrary(tables, "row_first")
    top = lib.row_index.ranked("For Sunbeam, NW, what fee applies on May 31, 2024 and the next day?")[0]
    assert "| Sunbeam | NW |" in top[0].text
    result = lib.search("What is the fee for Sunbeam, NW in FY2025?")["sources"]
    assert any("Sunbeam | NW" in x["text"] for x in result)
    assert any("Inventory, FY2025" in x["text"] for x in result)
    assert any("| Fee |" in x["text"] for x in result)


def test_row_code_preserves_leading_zeroes_and_qualified_edition(tables):
    lib = TableLibrary(tables, "row_first")
    first, _ = lib.row_index.ranked("What is the fee for code 00749 in FY 24?")[0]
    assert first.section.document.name == "edition-2024.md" and "| 00749 |" in first.text


def test_row_mode_falls_back_to_ordinary_qualifying_evidence(tables):
    query = "Which messages does the index describe?"
    assert TableLibrary(tables, "row_first").search(query) == ContextLibrary(tables, "context").search(query)
    assert TableLibrary(tables, "plain").search(query) == ContextLibrary(tables, "plain").search(query)


def test_row_additions_preserve_original_passage_prefix(tables):
    query = "What is the fee for code 00749 in FY 24?"
    base = ContextLibrary(tables, "plain").search(query)["sources"]
    extra = TableLibrary(tables, "row_context").search(query)["sources"]
    assert extra[: len(base)] == base
    for row in extra:
        original = (tables / row["document"]).read_text().splitlines(keepends=True)
        assert row["text"] == "".join(original[row["start_line"] - 1 : row["end_line"]])


def test_years_and_mixed_or_cross_year_seasons():
    assert fiscal_years("FY24 through FY2025") == {2024, 2025}
    assert month_day("2024-02-29") == (2, 29) and month_day("Feb 30") is None
    cycle = ((10, 1), (2, 29))
    assert in_period(date(2024, 2, 29), (None, None), cycle)
    assert not in_period(date(2024, 3, 1), (None, None), cycle)
