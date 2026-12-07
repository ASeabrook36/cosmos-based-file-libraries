import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from fli_demo.worksheet_store import WorksheetStore, item_id


def make_book(folder, name="stock.xlsx"):
    wb = Workbook()
    ws = wb.active
    ws.title = "Stock"
    ws.append(["row headers in column A and column headers in rows 3 through 4"])
    ws.append(["Published stock"])
    ws.append(["Branch", "Before", None, "After"])
    ws.append([None, "Count", "Weight", "Count", "Weight"])
    ws.append(["York", 0, None, 6, "(X)"])
    ws.append(["New York", 3, 9, None, 7])
    ws.append([".York", None, "-", 4, 8])
    ws.append(["Release Date: January 2026"])
    for span in ["A1:E1", "A2:E2", "A3:A4", "B3:C3", "D3:E3", "A8:E8"]:
        ws.merge_cells(span)
    path = folder / name
    wb.save(path)
    return path


def test_reopened_layouts_preserve_duplicate_keys_empty_slots_and_path_geometry(tmp_path):
    p = make_book(tmp_path)
    outputs = {}
    for mode in ("inline", "shared"):
        db = tmp_path / (mode + ".sqlite")
        w = WorksheetStore.create(db, mode)
        rev = w.publish(p)
        assert w.publish(p) == rev
        w.close()
        s = WorksheetStore(db)
        s.get(p.name, "not listed")
        assert s.last_reads == {"active": 1, "rows": 1}
        outputs[mode] = out = s.get(p.name, "york")
        assert [r["nativeRow"] for r in out["matches"]] == [5, 7]
        assert out["source"]["workbookSHA256"] == hashlib.sha256(p.read_bytes()).hexdigest()
        assert s.last_reads == (
            {"active": 1, "rows": 1, "headers": 1} if mode == "shared" else {"active": 1, "rows": 1}
        )
        assert s.get(p.name, "New York")["matches"][0]["nativeRow"] == 6
        assert s.last_reads == {"active": 1, "rows": 1}
        v = out["matches"][0]["values"]
        assert v["B"]["value"] == "0" and v["C"]["value"] is None
        assert v["E"]["value"] == "(X)" and out["matches"][1]["values"]["C"]["value"] == "-"
        assert v["B"]["headerPath"] == [{"range": "B3:C3", "text": "Before"}, {"range": "B4", "text": "Count"}]
        assert v["D"]["headerPath"] == [{"range": "D3:E3", "text": "After"}, {"range": "D4", "text": "Count"}]
        assert [r["rowLabel"]["value"] for r in out["matches"]] == ["York", ".York"]
        assert out["context"] == [
            {"role": "title", "row": 2, "cells": {"A2:E2": "Published stock"}},
            {"role": "date", "row": 8, "cells": {"A8:E8": "Release Date: January 2026"}},
        ]
        assert list(s.get(p.name, "York", columns=["B"])["matches"][0]["values"]) == ["B"]
        with pytest.raises(ValueError, match="column"):
            s.get(p.name, "York", columns=["ZZ"])
        s.close()
    assert outputs["inline"] == outputs["shared"]


@pytest.mark.parametrize("layout", ["inline", "shared"])
def test_revision_switch_cache_and_failed_publication_are_atomic(tmp_path, layout):
    p = make_book(tmp_path)
    db = tmp_path / "data.sqlite"
    s = WorksheetStore.create(db, layout)
    r1 = s.publish(p)
    first = s.get(p.name, "York")
    first["context"][0]["cells"].clear()
    assert s.get(p.name, "York")["context"][0]["cells"]
    book = load_workbook(p)
    sheet = book.active
    sheet["B3"] = "Baseline"
    sheet["B5"] = 18
    book.save(p)
    r2 = s.publish(p, expected_revision=r1)
    assert r1 != r2
    result = s.get(p.name, "York", expected_revision=r2)
    assert result["matches"][0]["values"]["B"]["headerPath"][0]["text"] == "Baseline"
    assert result["matches"][0]["values"]["B"]["value"] == "18"
    with pytest.raises(ValueError, match="active"):
        s.get(p.name, "York", expected_revision=r1)
    with pytest.raises(ValueError, match="changed"):
        s.publish(p, expected_revision=r1)
    # Write a legal multi-byte cell that pushes the complete row beyond the experimental item ceiling.
    sheet["E7"] = "星" * 25000
    book.save(p)
    before = s.db.execute("SELECT count(*) FROM item").fetchone()
    with pytest.raises(ValueError, match="64 KiB"):
        s.publish(p, expected_revision=r2)
    assert s.db.execute("SELECT count(*) FROM item").fetchone() == before and s.get(p.name, "York") == result
    s.close()
    with pytest.raises(ValueError, match="different"):
        WorksheetStore.create(db, layout, "another-library")


def test_swapped_immutable_row_and_header_cannot_cross_sources(tmp_path):
    books = [make_book(tmp_path, n) for n in ("north.xlsx", "south.xlsx")]
    db = tmp_path / "shared.sqlite"
    s = WorksheetStore.create(db, "shared")
    a, b = [s.publish(p) for p in books]
    assert a != b
    p = s.partition(books[0].name)
    q = s.partition(books[1].name)
    for akey, bkey in [(item_id(a, "york"), item_id(b, "york")), ("headers:" + a, "headers:" + b)]:
        current = s.db.execute("SELECT digest,body FROM item WHERE pk=? AND id=?", (p, akey)).fetchone()
        swapped = s.db.execute("SELECT digest,body FROM item WHERE pk=? AND id=?", (q, bkey)).fetchone()
        s.db.execute("UPDATE item SET digest=?,body=? WHERE pk=? AND id=?", (*swapped, p, akey))
        raw = WorksheetStore(db, header_cache=False)
        with pytest.raises(ValueError, match="identity"):
            raw.get(books[0].name, "York")
        raw.close()
        s.db.execute("UPDATE item SET digest=?,body=? WHERE pk=? AND id=?", (*current, p, akey))
    s.close()


def test_cli_and_on_disk_digest_check(tmp_path):
    book = make_book(tmp_path)
    db = tmp_path / "shared.sqlite"
    cli = [sys.executable, "-m", "fli_demo.worksheet_store"]
    subprocess.run([*cli, "build", str(db), str(book), "--layout", "shared"], capture_output=True, check=True)
    result = json.loads(subprocess.check_output([*cli, "get", str(db), book.name, "York", "--column", "D"]))
    assert result["pointReads"] == {"active": 1, "rows": 1, "headers": 1}
    assert result["evidence"]["matches"][0]["values"]["D"]["address"] == "D5"
    with sqlite3.connect(db) as connection:
        connection.execute("UPDATE item SET digest='broken' WHERE id LIKE 'rows:%'")
    reader = WorksheetStore(Path(db))
    with pytest.raises(ValueError, match="corrupt"):
        reader.get(book.name, "York")
    reader.close()
