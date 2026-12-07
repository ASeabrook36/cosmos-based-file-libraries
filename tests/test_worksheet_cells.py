from pathlib import Path

import pytest

from fli_demo.worksheet_cells_mcp import CellServer

CORPUS = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/census/corpus"


def test_same_printed_words_retain_two_parent_paths_and_original_cells():
    server = CellServer(CORPUS)
    reply = server.call(
        "read_worksheet_cells",
        {"row": "South Dakota", "workbooks": ["census25-chg.xlsx.md"], "header_filters": ["2024 percent"]},
    )
    cells = reply["cells"]
    assert [v["cell"] for v in cells] == ["Q52", "U52"]
    assert cells[0]["value"] == "0.8611707348642555" and cells[1]["value"] == "12"
    assert cells[1]["headers"][0] == "National Ranking of Regions and States"
    assert cells[1]["headerCells"] == ["T3:W3", "T4:U4", "U5"]
    assert all(
        (CORPUS / s["document"]).read_text().splitlines()[s["start_line"] - 1 : s["end_line"]] == s["text"].splitlines()
        for s in reply["sources"]
    )
    assert any(s["start_line"] <= 71 <= s["end_line"] for s in reply["sources"])


def test_pagination_reconstructs_every_original_candidate_without_a_guessed_edition():
    server = CellServer(CORPUS)
    packet = server.call("read_worksheet_cells", {"row": "South Dakota"})
    cells = list(packet["cells"])
    while packet["nextOffset"] is not None:
        packet = server.call("read_worksheet_cells", {"row": "South Dakota", "offset": packet["nextOffset"]})
        cells.extend(packet["cells"])
    assert packet["matchingRows"] == 4
    assert len({(v["workbook"], v["cell"]) for v in cells}) == len(cells) == packet["matchingCells"]
    assert {v["workbook"] for v in cells} == set(server.library.grids)
    assert not server.call("read_worksheet_cells", {"row": "a missing area"})["cells"]
    sub = server.call("read_worksheet_cells", {"row": "South Dakota", "header_filters": ["invented"]})
    assert sub["matchingRows"] == 4 and sub["matchingCells"] == 0 and len(sub["availableColumns"]) == 4


def test_matched_passage_controls_call_limits_and_bad_arguments():
    search, cells = (CellServer(CORPUS, mode, 1) for mode in ("passages", "cells"))
    query = {"query": "How large was South Dakota in the 2024 publication?"}
    assert search.call("search_passages", query) == cells.call("search_passages", query)
    with pytest.raises(ValueError, match="allowance"):
        cells.call("read_worksheet_cells", {"row": "South Dakota"})
    with pytest.raises(ValueError, match="Unknown worksheet tool"):
        search.call("read_worksheet_cells", {"row": "South Dakota"})
    ok = CellServer(CORPUS)
    for extra in ({"workbooks": ["absent"]}, {"columns": ["Q52"]}, {"header_filters": "2024"}, {"offset": -1}):
        with pytest.raises(ValueError):
            ok.call("read_worksheet_cells", {"row": "South Dakota", **extra})
