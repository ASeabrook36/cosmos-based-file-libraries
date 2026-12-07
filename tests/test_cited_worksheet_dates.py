import json
import subprocess
import sys

import pytest
from openpyxl import Workbook

from fli_demo.cited_worksheet_dates_mcp import CitedWorksheetDatesServer
from fli_demo.precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from fli_demo.worksheet_grid import project

POINT = "In edition 2025, what was Juniper's count on April 19, 2024?"


def write_workbook(root, edition, count=11):
    book = Workbook()
    sheet = book.active
    sheet.title = "Turnstiles"
    for coord, value in {
        "A1:F1": "Table with row headers in column A and column headers in rows 3 through 4.",
        "A2:F2": f"Turnstile tally, Edition {edition}",
        "A3:A4": "Hall",
        "B3:C3": "Count on April 19",
        "D3:E3": "Change, April 19, 2023 through April 19, 2024",
    }.items():
        sheet.merge_cells(coord)
        sheet[coord.split(":")[0]] = value
    for coord, value in {
        "B4": "2023",
        "C4": "2024",
        "D4": "Entry",
        "E4": "Percent",
        "F3": "As of July 1, 2024",
    }.items():
        sheet[coord] = value
    sheet.append(["Juniper", 5, count, 6, 6, 19])
    sheet.append(["Willow", 8, 11, 7, 7, 23])
    sheet.merge_cells("A7:F7")
    sheet["A7"] = f"Release Date: December {edition}"
    path = root / "originals" / f"counts-{edition}.xlsx"
    book.save(path)
    book.close()
    source, grid = project(path)
    doc = path.name + ".md"
    (root / "corpus" / doc).write_text(source)
    (root / "provenance" / (doc + ".grid.json")).write_text(json.dumps(grid))
    return path


@pytest.fixture
def sheets(tmp_path):
    for folder in ("corpus", "provenance", "originals"):
        (tmp_path / folder).mkdir()
    for year in (2024, 2025):
        write_workbook(tmp_path, year)
    return tmp_path


def selected(server, question):
    packet = server.call("search_passages", {"query": question})
    return packet, [item for src in packet["sources"] for item in src.get("valuesUnderRequestedDates", [])]


def test_one_citation_exact_native_binding_and_equal_evidence(sheets):
    server = CitedWorksheetDatesServer(sheets / "corpus")
    packet, [hint] = selected(server, POINT)
    token = hint.pop("citation")
    assert packet == PreciseWorksheetLibrary(sheets / "corpus").search(POINT)
    proof = server.call("resolve_cell_citation", {"citation": token})
    assert proof["cell"] == ["C5", "11"]
    assert proof["row"] == ["A5", "Juniper"]
    assert proof["headers"] == [["B3:C3", "Count on April 19"], ["C4", "2024"]]
    assert proof["rowHeaders"] == [["A3:A4", "Hall"]]
    assert proof["title"] == [["A2:F2", "Turnstile tally, Edition 2025"]]
    assert proof["release"] == [["A7:F7", "Release Date: December 2025"]]
    assert proof["worksheet"] == "Turnstiles"
    name = "counts-2025.xlsx.md"
    assert proof["document"] == name and proof["workbook"] == name[:-3]
    grid = json.loads((sheets / "provenance" / (name + ".grid.json")).read_bytes())
    assert (proof["sourceSHA256"], proof["workbookSHA256"]) == (grid["sourceSHA256"], grid["workbookSHA256"])
    assert proof["references"] == [f"{name}:L{i}-L{i}" for i in (2, 3, 4, 5, 7)]
    assert all(
        any(s["document"] == name and s["start_line"] <= i <= s["end_line"] for s in packet["sources"])
        for i in (2, 3, 4, 5, 7)
    )
    proof["headers"].clear()
    hint["headerCells"].clear()
    assert server.call("resolve_cell_citation", {"citation": token})["headers"][0][0] == "B3:C3"
    assert selected(server, POINT)[1][0]["citation"] == token


def test_same_values_revisions_different_cells_and_absence(sheets):
    server = CitedWorksheetDatesServer(sheets / "corpus")
    _, hints = selected(server, "Give Juniper and Willow's changes from April 19, 2023 through April 19, 2024.")
    resolved = [server.call("resolve_cell_citation", {"citation": h["citation"]}) for h in hints]
    assert {(p["workbook"], p["cell"][0]) for p in resolved} == {
        (f"counts-{year}.xlsx", address) for year in (2024, 2025) for address in ("D5", "E5", "D6", "E6")
    }
    assert len(set(p["citation"] for p in resolved)) == 8
    packet, hints = selected(server, "What is Juniper's count on July 1, 2024?")
    assert not hints and all(s["citation"] for s in packet["sources"])
    unsupported = CitedWorksheetDatesServer(sheets / "corpus", originals=sheets / "unavailable")
    assert selected(unsupported, POINT)[0] == PreciseWorksheetLibrary(sheets / "corpus").search(POINT)


def test_reject_unissued_forged_and_superseded_citations(sheets):
    server = CitedWorksheetDatesServer(sheets / "corpus")
    token = selected(server, POINT)[1][0]["citation"]
    other_session = CitedWorksheetDatesServer(sheets / "corpus")
    for candidate in (token[1:-1], "[cell-0000000000000000]", {}, token):
        with pytest.raises(ValueError, match="Unknown or stale"):
            other_session.call("resolve_cell_citation", {"citation": candidate})
    original = sheets / "originals" / "counts-2025.xlsx"
    original.write_bytes(original.read_bytes() + b"changed")
    with pytest.raises(ValueError, match="differs"):
        CitedWorksheetDatesServer(sheets / "corpus")
    write_workbook(sheets, 2025, count=17)
    revised = CitedWorksheetDatesServer(sheets / "corpus")
    assert selected(revised, POINT)[1][0]["citation"] != token
    with pytest.raises(ValueError, match="Unknown or stale"):
        revised.call("resolve_cell_citation", {"citation": token})


def test_stdio_discovery_search_and_open(sheets):
    corpus = sheets / "corpus"
    token = selected(CitedWorksheetDatesServer(corpus), POINT)[1][0]["citation"]
    ops = [
        ("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test"}}),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", {"name": "resolve_cell_citation", "arguments": {"citation": token}}),
        ("tools/call", {"name": "search_passages", "arguments": {"query": POINT}}),
        ("tools/call", {"name": "resolve_cell_citation", "arguments": {"citation": token}}),
    ]
    lines = [
        json.dumps({"jsonrpc": "2.0", "method": m, "params": p, **({} if i == 1 else {"id": i})})
        for i, (m, p) in enumerate(ops)
    ]
    child = subprocess.run(
        [sys.executable, "-m", "fli_demo.cited_worksheet_dates_mcp", "--corpus", str(corpus)],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    init, listing, before, search, after = [json.loads(line)["result"] for line in child.stdout.splitlines()]
    assert "cell citation" in init["instructions"]
    assert {t["name"] for t in listing["tools"]} == {"search_passages", "resolve_cell_citation"}
    assert before["isError"]
    assert token in search["content"][0]["text"]
    assert json.loads(after["content"][0]["text"]) == after["structuredContent"]
    assert after["structuredContent"]["cell"] == ["C5", "11"]
