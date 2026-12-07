import hashlib
import io
from pathlib import Path

import pytest
from openpyxl import Workbook

from demo.library_transfer.capabilities.native_service import documents
from demo.library_transfer.table_mcp import receipts
from demo.library_transfer.table_mcp.service import opened
from demo.library_transfer.table_mcp.sources import tables


def md(body):
    raw = body.encode()
    rec = dict(kind="lines", allowStructure=True, file="data.md", sourceSHA256=hashlib.sha256(raw).hexdigest())
    return tables("data.md.md", rec, body.splitlines(), raw)


def test_markdown_receipt_contains_exact_original_header_and_source_offsets():
    text = "A heading\n\n| Code | Units |\n| --- | --- |\n| β-1 | 12 |\n| γ-4 | 7 |\n"
    (t,) = md(text)
    p = dict(op="sum", column=1, filters=[dict(column=0, operator="eq", value="β-1")])
    ans, proof, sig = receipts.evaluate(t, p)
    assert ans == ["12"]
    res = receipts.compact(t, p, ans, proof, sig)
    assert receipts.decode_ref(res["receipt"]) == (t.id, p, sig)
    ev = list(receipts.proof_events(t, p, proof))
    for o in ev:
        if o["kind"] == "row":
            continue
        first, span = o["address"].split("@")
        lo, hi = map(int, span.split(":"))
        assert text.splitlines()[int(first[1:]) - 1][lo:hi] == o["value"]
    rows = [r for r in ev if r["kind"] == "row"]
    assert [x["matched"] for x in rows] == [True, False]
    first = receipts.page(ev, 0, 2)
    assert first["nextOffset"] == 2 and first["totalEvents"] == len(ev)


@pytest.mark.parametrize(
    "body",
    [
        "| X | Y |\n| --- | --- |\n| 12 | 2 |\n| 31 |\n",
        "| X | Y |\n| --- | --- |\n| 12 | 2 |\n31 | 9\n",
        "| X | Y |\n| --- | --- |\n| 12 | 2 |\n| Total | 2 |\n",
        "| X | X |\n| --- | --- |\n| 12 | 2 |\n",
        "```text\n| X | Y |\n| --- | --- |\n| 12 | 2 |\n```",
        "| X | Y |\n| --- | --- |\n| a\\|b | 2 |\n",
    ],
)
def test_ambiguous_or_non_table_projection_cannot_be_calculated(body):
    assert md(body) == []


def book_data(format_code="General"):
    wb = Workbook()
    ws = wb.active
    ws.title = "Input"
    ws.append(["City", "Rate"])
    ws.append(["A", 0.25])
    ws.append(["B", 0.5])
    ws["B2"].number_format = format_code
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_numeric_format_and_partial_workbook_policy():
    raw = book_data("0%")
    ((suffix, lines, rec),) = documents(Path("example.xlsx"), raw)[0]
    rec.update(file="example.xlsx", sourceSHA256=hashlib.sha256(raw).hexdigest())
    (t,) = tables("example", rec, lines, raw)
    assert t.formats == [1] and t.coordinates[2][1] == "B3"
    with pytest.raises(ValueError, match="numeric presentation"):
        receipts.evaluate(t, dict(op="sum", column=1))
    assert receipts.evaluate(t, dict(op="countRows"))[0] == ["2"]
    assert not tables("example", dict(rec, selection="explicit"), lines, raw)
    assert not tables("example", dict(rec, hiddenRows=[2]), lines, raw)
    with pytest.raises(ValueError, match="changed"):
        tables("example", rec, lines, raw + b"x")


def test_numeric_units_and_argument_types():
    (t,) = md("| Name | Amount |\n| --- | --- |\n| a | $8 |\n| b | €20 |")
    for plan in (
        {"op": []},
        {"op": "countRows", "column": 1},
        {"op": "sum", "column": True},
        {"op": "sum", "column": 1},
        {"op": "countRows", "filters": [dict(column=1, operator=[], value="3")]},
        {"op": "countRows", "filters": [dict(column=1, operator="gt", value="3")]},
    ):
        with pytest.raises(ValueError):
            receipts.evaluate(t, plan)
    for bad in ("broken", "c1.foo.x.y", {}, 1):
        with pytest.raises(ValueError):
            receipts.decode_ref(bad)


def test_markdown_action_survives_reinstall_and_rejects_changed_original(tmp_path):
    src = tmp_path / "library"
    src.mkdir()
    doc = src / "register.md"
    prose = src / "terms.txt"
    doc.write_text("| Code | Units |\n| --- | --- |\n| ALPHA | 8 |\n| ALPHA | 13 |\n| BETA | 2 |")
    prose.write_text("Units listed in the register represent complete packages.")
    cache = tmp_path / "cache.sqlite"
    with opened(src, cache) as server:
        view = server.call("search_library", dict(query="ALPHA register Units", max_tokens=160))
        seed = next(t for h in view["hits"] for t in h.get("tableCalculations", []))
        assert all("tableCalculations" not in h for h in view["hits"] if h["document"] == "terms.txt.md")
        args = dict(
            table=seed["table"],
            revision=seed["revision"],
            expression=dict(op="sum", column=1, filters=[dict(column=0, operator="eq", value="ALPHA")]),
        )
        result = server.call("calculate_table", args)
        ref = result["receipt"]
        assert result["value"] == ["21"]
        with pytest.raises(ValueError):
            server.call("calculate_table", dict(args, revision="stale"))
        with pytest.raises(ValueError):
            server.call("calculate_table", dict(args, expression=dict(op="eval", code="3+4")))
        opened_page = server.call("open_calculation", dict(receipt=ref, limit=3))
        with pytest.raises(ValueError):
            server.call("open_calculation", dict(receipt=ref[:-1] + ("0" if ref[-1] != "0" else "1"), limit=3))
        with pytest.raises(ValueError):
            server.call("open_calculation", dict(receipt=ref, limit=1000))
    with opened(src, cache) as server:
        assert server.call("open_calculation", dict(receipt=ref, limit=3)) == opened_page
        doc.write_text(doc.read_text().replace("13", "14"))
        with pytest.raises(ValueError, match="changed"):
            server.call("open_calculation", dict(receipt=ref))
        with pytest.raises(ValueError, match="changed"):
            server.call("calculate_table", args)
    with opened(src, cache) as server:
        with pytest.raises(ValueError, match="Unknown original"):
            server.call("open_calculation", dict(receipt=ref))
