"""Regression checks for the optional durable worksheet evidence surface."""

import json
import sqlite3

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from fli_demo.context_projection_records import sha
from fli_demo.file_library_import import build
from fli_demo.stored_worksheet_reader import TOOL, StoredWorksheetServer
from fli_demo.worksheet_cells_mcp import CellServer
from fli_demo.worksheet_store import WorksheetStore, item_id


def make_book(path, width=5):
    b = Workbook()
    s = b.active
    s.title = "Districts"
    last = get_column_letter(width)
    s.append(["Row headers in column A and column headers in rows 3 through 4"])
    s.append(["Service amounts"])
    s.append(["Place", "Older", None, "Newer"] + [None] * (width - 4))
    s.append([None, "Number", "Share"] + [f"Value {n}" for n in range(4, width + 1)])
    s.append(["York", 0, None, 6, "(X)"] + [None] * (width - 5))
    s.append([".York", None, "-", 4, 8] + [None] * (width - 5))
    s.append(["New York", 3, 9, 7, 11] + [0] * (width - 5))
    s.append(["Release Date: March 2026"])
    for area in ["A1:" + last + "1", "A2:" + last + "2", "A3:A4", "B3:C3", "D3:" + last + "3", "A8:" + last + "8"]:
        s.merge_cells(area)
    b.save(path)
    b.close()
    return path


@pytest.fixture
def scoped(tmp_path):
    raw = tmp_path / "original files"
    raw.mkdir()
    p = make_book(raw / "Field rates.xlsx")
    lib = tmp_path / "scope"
    build(raw, lib)
    database = tmp_path / "store.db"
    store = WorksheetStore.create(database, "shared", "scope")
    revision = store.publish(p)
    foreign = make_book(tmp_path / "Foreign.xlsx")
    store.publish(foreign)
    view = StoredWorksheetServer(lib / "corpus", database, "scope")
    try:
        yield p, lib, database, store, view, revision
    finally:
        view.store.close()
        view.library.db.close()
        view.grid.db.close()
        store.close()


DOC = "Field%20rates.xlsx.md"


def request(view, row="York", **args):
    return view.call(TOOL, {"row": row, "workbooks": [DOC], **args})


def test_exact_duplicates_zeros_blanks_markers_filters_and_native_references(scoped):
    _, lib, _, _, server, rev = scoped
    original = CellServer(lib / "corpus")
    try:
        args = {"row": "York", "workbooks": [DOC], "columns": ["e", "C", "B"]}
        packet = server.call(TOOL, args)
        assert packet["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1, "headers": 1}
        assert {k: v for k, v in packet.items() if k != "worksheetStore"} == original.call(TOOL, args)
        assert [c["value"] for c in packet["cells"]] == ["0", None, "(X)", None, "-", "8"]
        assert [c["row"] for c in packet["cells"]] == ["York"] * 3 + [".York"] * 3
        assert packet["cells"][0]["headerCells"] == ["B3:C3", "B4"]
        assert packet["worksheetStore"]["source"]["workbook"] == "Field rates.xlsx"
        assert [c["role"] for c in packet["worksheetStore"]["context"]] == ["title", "date"]
        again = request(server, header_filters=["Older Number"], expected_revision=rev)
        assert again["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1}
        assert [v["cell"] for v in again["cells"]] == ["B5", "B6"]
        absent = request(server, "Neverland")
        assert absent["matchingRows"] == 0 and not absent["sources"] and not absent["worksheetStore"]["context"]
        assert absent["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1}
        assert server.call("open_section", {"citation": packet["sources"][0]["citation"]})["sources"]
    finally:
        original.library.db.close()


@pytest.mark.parametrize(
    "args",
    [
        {"row": "York", "workbooks": ["Foreign.xlsx.md"]},
        {"row": "York", "workbooks": ["../Foreign.xlsx.md"]},
        {"row": "York", "workbooks": [DOC, DOC]},
        {"row": "York", "columns": ["B"]},
        {"row": "York", "workbooks": [DOC], "expected_revision": "f" * 64},
        {"row": "York", "workbooks": [DOC], "columns": ["F"]},
        {"row": "York", "workbooks": [DOC], "offset": 10**5},
        {"row": "York", "workbooks": [DOC], "columns": []},
        {"row": "York", "workbooks": [DOC], "header_filters": ["!!!"]},
    ],
)
def test_rejects_unknown_scope_generation_or_invalid_input(scoped, args):
    _, _, _, _, server, _ = scoped
    assert "Foreign" not in str(server.tool_list())
    with pytest.raises(ValueError):
        server.call(TOOL, args)


def test_wrong_store_library_and_stale_active_generation(scoped):
    p, lib, db, store, server, revision = scoped
    with pytest.raises(ValueError, match="logical library"):
        StoredWorksheetServer(lib / "corpus", db, "other")
    assert request(server, "New York")["worksheetStore"]["revision"] == revision
    b = load_workbook(p)
    b.active["D7"] = 73
    b.save(p)
    b.close()
    assert store.publish(p, expected_revision=revision) != revision
    with pytest.raises(ValueError, match="no longer active"):
        request(server, "New York")
    with pytest.raises(ValueError, match="no longer active"):
        server.call("search_passages", {"query": "In Field rates.xlsx, show the New York row in the service table."})


def tamper(store, book, key, mutate):
    pk = store.partition(book)
    blob = store.db.execute("SELECT body FROM item WHERE pk=? AND id=?", (pk, key)).fetchone()[0]
    data = json.loads(blob)
    mutate(data)
    raw = json.dumps(data, separators=(",", ":")).encode()
    store.db.execute("UPDATE item SET body=?,digest=? WHERE pk=? AND id=?", (raw, sha(raw), pk, key))


@pytest.mark.parametrize("fault", ["native", "value", "missing", "header", "date"])
def test_even_rehashed_store_items_must_match_selected_view(scoped, fault):
    p, _, _, store, server, revision = scoped
    if fault == "native":
        tamper(store, p.name, "active", lambda r: r["source"].update(workbookSHA256="a" * 64))
    elif fault == "value":
        tamper(store, p.name, item_id(revision, "new york"), lambda r: r["rows"][0][1].__setitem__(1, "777"))
    elif fault == "missing":
        store.db.execute(
            "DELETE FROM item WHERE pk=? AND id=?", (store.partition(p.name), item_id(revision, "new york"))
        )
    elif fault == "header":
        tamper(store, p.name, "headers:" + revision, lambda r: r["labels"].update(B4="Invented measure"))
    else:
        tamper(
            store, p.name, "headers:" + revision, lambda r: r["context"][0]["cells"].update({"A2:E2": "invented title"})
        )
    with pytest.raises(ValueError, match="differs|differ"):
        request(server, "New York")


def test_corpus_sidecar_cannot_rename_its_native_workbook(scoped):
    _, lib, db, _, _, _ = scoped
    p = lib / "provenance" / (DOC + ".grid.json")
    g = json.loads(p.read_bytes())
    g["workbook"] = "Foreign.xlsx"
    p.write_text(json.dumps(g))
    with pytest.raises(ValueError, match="identity"):
        StoredWorksheetServer(lib / "corpus", db, "scope")


def test_page_bound_and_ambiguous_lookups_keep_explicit_navigation(tmp_path):
    src = tmp_path / "raw"
    src.mkdir()
    p = make_book(src / "width.xlsx", 28)
    lib = tmp_path / "scope"
    build(src, lib)
    db = tmp_path / "db"
    writer = WorksheetStore.create(db, "shared", "scope")
    writer.publish(p)
    writer.close()
    view = StoredWorksheetServer(lib / "corpus", db, "scope")
    try:
        ans = {"row": "New York", "workbooks": ["width.xlsx.md"]}
        first = view.call(TOOL, ans)
        assert len(first["cells"]) == 24 and first["matchingCells"] == 27
        second = view.call(
            TOOL, {**ans, "offset": first["nextOffset"], "expected_revision": first["worksheetStore"]["revision"]}
        )
        assert len(second["cells"]) == 3 and second["nextOffset"] is None
        assert len({r["cell"] for r in first["cells"] + second["cells"]}) == 27
        q = "In width.xlsx, show the New York row of the service table."
        rich = view.call("search_passages", {"query": q})
        assert "storedWorksheet" not in rich
        assert rich["worksheetReadMore"]["name"] == TOOL
        q = "In width.xlsx, show the York row of the service table."
        many = view.call("search_passages", {"query": q})
        assert many["indexedRows"]["matchedRows"] == 2 and "storedWorksheet" not in many
    finally:
        view.store.close()
        view.library.db.close()
        view.grid.db.close()


def test_sqlite_handle_is_read_only(scoped):
    _, _, _, _, view, _ = scoped
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        view.store.db.execute("DELETE FROM item")


def test_live_stdio_store_calls_cannot_consume_sibling_answer_material(scoped, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    from fli_demo.section_mcp import PROTOCOL

    _, lib, db, _, _, _ = scoped
    assessment = lib / "evaluation"
    assessment.mkdir()
    (assessment / "gold.json").write_text('{"B7": "999999"}')
    (assessment / "questions.json").write_text("unrelated")
    program = Path(__file__).resolve().parent / "ask.py"
    # Refuse, flag and preserve evidence of any attempt to enumerate or open the assessment directory.
    audit_driver = """
import json, os, pathlib, runpy, sys
assess = pathlib.Path(sys.argv[1]).resolve()
attempts = []
def check(event, args):
    if event in ("open","os.listdir","os.scandir") and args and isinstance(args[0],(str,bytes,os.PathLike)):
        if pathlib.Path(os.fsdecode(args[0])).absolute().is_relative_to(assess):
            attempts.append(event)
            raise PermissionError("Evaluation files have been denied")
sys.addaudithook(check)
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0],run_name="__main__")
assert not attempts
"""
    cmds = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "guarded-reader", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "search_passages",
                "arguments": {"query": "In Field rates.xlsx, show the New York row of the service table."},
            },
        },
        {
            "id": 4,
            "method": "tools/call",
            "params": {"name": TOOL, "arguments": {"row": "New York", "workbooks": [DOC], "columns": ["B"]}},
        },
    ]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            audit_driver,
            str(assessment),
            str(program),
            str(lib),
            "--worksheet-store",
            str(db),
            "--serve",
        ],
        input="".join(json.dumps({"jsonrpc": "2.0", **obj}) + "\n" for obj in cmds),
        text=True,
        capture_output=True,
        cwd=tmp_path,
        check=True,
        timeout=20,
    )
    out = [json.loads(line) for line in result.stdout.splitlines()]
    assert [r["id"] for r in out] == [1, 2, 3, 4] and not result.stderr
    natural, exact = (r["result"]["structuredContent"] for r in out[-2:])
    assert any(c["cell"] == "B7" and c["value"] == "3" for c in natural["storedWorksheet"]["cells"])
    assert exact["cells"][0]["value"] == "3"
    assert "999999" not in result.stdout
