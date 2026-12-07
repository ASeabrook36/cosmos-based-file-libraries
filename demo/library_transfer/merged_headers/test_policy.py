from openpyxl import Workbook

from demo.library_transfer.merged_headers.policy import NativeSheet, typed_compatible


def sample():
    ws = Workbook().active
    for row in [
        ["Area", "Domestic", None, "Export", None],
        ["Region", "2020", "2021", "2020", "2021"],
        ["North", 4, 8, 11, 7],
        ["South", 3, 7, 5, 10],
    ]:
        ws.append(row)
    ws.merge_cells("B1:C1")
    ws.merge_cells("D1:E1")
    return ws


def test_native_source_merged_parent_and_stale_receipts():
    source = NativeSheet(sample())
    proof = source.interpret("B1:C1", (3, 3), "revision-a")
    assert (proof["header"], proof["childText"], proof["value"]) == ("Domestic", "2021", "8")
    assert source.reopen(proof, "revision-a")
    assert not source.reopen(proof, "revision-b")
    assert not source.reopen(dict(proof, cell="E3"), "revision-a")


def test_scope_and_false_title():
    ws = sample()
    src = NativeSheet(ws)
    assert src.interpret("B1:C1", (3, 5), "a") is None
    ws.unmerge_cells("B1:C1")
    ws.unmerge_cells("D1:E1")
    ws["B1"] = "Annual statistical tables"
    ws["D1"] = None
    ws.merge_cells("B1:E1")
    assert NativeSheet(ws).interpret("B1:E1", (3, 3), "a") is None


def test_absent_inner_header_and_semantic_conflicts():
    ws = sample()
    ws["C2"] = None
    assert NativeSheet(ws).interpret("B1:C1", (3, 3), "a") is None
    assert typed_compatible("Month", ["North Inc", "South Inc", "East Inc"]) is False
    assert typed_compatible("Month", ["jan", "June", "11"]) is True
    assert typed_compatible("Unknown", ["x", "y", "z"]) is None
    assert typed_compatible("Year", [2004, 2015]) is None
