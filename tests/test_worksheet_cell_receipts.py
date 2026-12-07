import copy
import json
import shutil
from pathlib import Path

import pytest

from fli_demo.worksheet_cell_receipts import CellReceiptServer, path_for
from fli_demo.worksheet_cells_mcp import CellServer

CORPUS = Path(__file__).resolve().parents[1] / "demo/source_context/libraries/census/corpus"
DOC = "census25-chg.xlsx.md"


@pytest.fixture(scope="module")
def server():
    return CellReceiptServer(CORPUS, max_calls=None)


def test_same_tools_and_sources_on_both_arms(server):
    ordinary = CellReceiptServer(CORPUS, "ordinary")
    frozen = CellServer(CORPUS, "cells")
    assert ordinary.tools == server.tools and set(ordinary.tools) == set(frozen.tools)
    for tool, args in (
        ("search_passages", {"query": "population Arizona"}),
        ("search_worksheet", {"query": "population Arizona"}),
        ("read_worksheet_cells", {"row": "Arizona", "workbooks": [DOC], "columns": ["U"]}),
    ):
        a = server.call(tool, args)
        b = ordinary.call(tool, args)
        assert b == frozen.call(tool, args) == {k: v for k, v in a.items() if k != "cellCitations"}
        assert ("cellCitations" in a) == (tool != "search_passages")


def test_only_model_selected_handles_are_expanded(server):
    p = server.call("read_worksheet_cells", {"row": "Arizona", "workbooks": [DOC], "columns": ["U", "W"]})
    meta = p["cellCitations"][DOC]
    a, b = meta["cells"].values()
    row = next(iter(p["cells"]))["cell"][1:]
    raw = f"Claim A {a}. Claim B {b}. Wrong value 9999."
    r, used, issue = server.resolve(raw, [p])
    assert used == [a[1:-1], b[1:-1]] and issue is None
    assert r == (
        "Claim A "
        + f"[{DOC}:L2-L5] [{DOC}:L{row}-L{row}] [{DOC}:L71-L71] (worksheet cell U{row}). Claim B "
        + f"[{DOC}:L2-L5] [{DOC}:L{row}-L{row}] [{DOC}:L71-L71] (worksheet cell W{row}). Wrong value 9999."
    )
    assert server.resolve("The rendered cell-level value is 9999.", [p]) == (
        "The rendered cell-level value is 9999.",
        [],
        None,
    )
    for missing in ("[cell-deadbeefdeadbeef]", "[cell-bad]", a[1:-1], a.upper()):
        assert server.resolve(missing, [p]) == (missing, [], "Unknown or malformed cell citation")


def test_no_cross_packet_sources_or_offpage_receipts(server):
    p = server.call("read_worksheet_cells", {"row": "Illinois", "workbooks": [DOC], "columns": ["U"]})
    body, refs = next(iter(server.bindings(p).values()))
    assert body["headers"][0][0] == "T3:W3" and [x[0] for x in body["headers"]] == ["T3:W3", "T4:U4", "U5"]
    assert len(p["cellCitations"][DOC]["cells"]) == 1 and len(refs) == 3
    omitted = copy.deepcopy(p)
    omitted["sources"] = [s for s in omitted["sources"] if s["end_line"] != 71]
    assert server.bindings(omitted) == {}
    with pytest.raises(ValueError, match="Delivered cell citations"):
        server.resolve("unchanged", [omitted])
    all_pages = []
    offset = 0
    while offset is not None:
        page = server.call("read_worksheet_cells", {"row": "Illinois", "offset": offset})
        actual = {(doc, cell) for doc, meta in page["cellCitations"].items() for cell in meta["cells"]}
        assert actual == {(v["workbook"], v["cell"]) for v in page["cells"]}
        all_pages += list(actual)
        offset = page["nextOffset"]
    assert len(all_pages) == len(set(all_pages)) == 55


@pytest.mark.parametrize("kind", ["source", "native", "column", "handle", "digest", "book"])
def test_tamper_fails_closed(server, kind):
    p = server.call("read_worksheet_cells", {"row": "Kansas", "workbooks": [DOC], "columns": ["U"]})
    if kind == "source":
        p["sources"][0]["text"] += "!"
    elif kind == "native":
        p["cells"][0]["value"] = "999"
    elif kind == "column":
        p["cells"][0]["headerCells"][0] = "I3:O3"
    elif kind == "handle":
        p["cellCitations"][DOC]["cells"][p["cells"][0]["cell"]] = "[cell-0000000000000000]"
    elif kind == "book":
        p["cellCitations"][DOC]["workbook"] = "census24-chg.xlsx"
    else:
        p["cellCitations"][DOC]["workbookSHA256"] = "0" * 64
    with pytest.raises(ValueError):
        server.resolve("value", [p])


def test_absent_dimensions_remain_absent(server):
    p = server.call("read_worksheet_cells", {"row": "Ontario", "columns": ["U"]})
    assert p["matchingRows"] == 0 and "cellCitations" not in p
    q = server.call("read_worksheet_cells", {"row": "California", "workbooks": [DOC], "header_filters": ["births"]})
    assert q["matchingCells"] == 0 and "availableColumns" in q and "cellCitations" not in q


def test_distinct_worksheets_with_same_year_and_amount_remain_distinct(server):
    p = server.call("read_worksheet_cells", {"row": "Illinois", "columns": ["B"]})
    idx = p["cellCitations"]
    handles = [v for meta in idx.values() for v in meta["cells"].values()]
    assert len(set(handles)) == len(idx) == 4
    assert len({v["value"] for v in p["cells"]}) < 4
    a, b = handles[:2]
    assert server.resolve(a, [p])[1] == [a[1:-1]] and server.resolve(b, [p])[1] == [b[1:-1]]


def test_missing_duplicate_header_cover_rejected_and_marker_literal(server):
    hs = [("A2:B2", "Annual", (1, 2, 2, 2)), ("B3", "Count", (2, 3, 2, 3))]
    assert path_for("B", range(2, 4), hs) == [("A2:B2", "Annual"), ("B3", "Count")]
    assert path_for("B", range(2, 5), hs) == []
    assert path_for("B", range(2, 4), hs + [("B3:C3", "Cumulative", (2, 3, 3, 3))]) == []
    p = server.call("read_worksheet_cells", {"row": "United States", "workbooks": [DOC], "columns": ["I"]})
    body, _ = next(iter(server.bindings(p).values()))
    assert body["cell"][1] == "(X)" and "not applicable" not in json.dumps(body).lower()


def test_original_absent_stale_or_misidentified(tmp_path):
    snap = tmp_path / "corpus"
    snap.mkdir()
    (tmp_path / "provenance").mkdir()
    (tmp_path / "originals").mkdir()
    shutil.copy(CORPUS / DOC, snap / DOC)
    profile = tmp_path / "provenance" / (DOC + ".grid.json")
    shutil.copy(CORPUS.parent / "provenance" / profile.name, profile)
    a = {"row": "Ohio", "workbooks": [DOC], "columns": ["U"]}
    assert "cellCitations" not in CellReceiptServer(snap).call("read_worksheet_cells", a)
    native = tmp_path / "originals" / DOC.removesuffix(".md")
    native.write_text("stale")
    with pytest.raises(ValueError, match="digest"):
        CellReceiptServer(snap)
    shutil.copy(CORPUS.parent / "originals" / native.name, native)
    g = json.loads(profile.read_text())
    g["dateRows"] = [65]
    profile.write_text(json.dumps(g))
    with pytest.raises(ValueError, match="original coordinates"):
        CellReceiptServer(snap)


def test_blank_cell_and_incomplete_header_do_not_get_addresses(tmp_path):
    from openpyxl import Workbook

    from fli_demo.worksheet_grid import project

    for sub in ("originals", "provenance", "corpus"):
        (tmp_path / sub).mkdir()
    original = tmp_path / "originals" / "local.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.merge_cells("A1:D1")
    ws["A1"] = "table with row headers in column A and column headers in rows 3 through 4."
    ws.merge_cells("A2:D2")
    ws["A2"] = "Attendance"
    ws.merge_cells("A3:A4")
    ws["A3"] = "Place"
    ws.merge_cells("B3:D3")
    ws["B3"] = "Guests"
    ws["B4"] = "Adults"
    ws["D4"] = "Children"
    ws.append(["Yard", 23, 17, None])
    ws.append(["Field", 2, 3, 4])
    ws.merge_cells("A7:D7")
    ws["A7"] = "Release Date: June 2025"
    wb.save(original)
    wb.close()
    content, metadata = project(original)
    doc = "local.xlsx.md"
    (tmp_path / "corpus" / doc).write_text(content)
    (tmp_path / "provenance" / (doc + ".grid.json")).write_text(json.dumps(metadata))
    s = CellReceiptServer(tmp_path / "corpus")
    yard = s.call("read_worksheet_cells", {"row": "Yard"})
    assert {c["cell"]: c["value"] for c in yard["cells"]} == {"B5": "23", "C5": "17", "D5": None}
    assert list(yard["cellCitations"][doc]["cells"]) == ["B5"]
    field = s.call("search_worksheet", {"query": "Field"})
    assert set(field["cellCitations"][doc]["cells"]) == {"B6", "D6"}
