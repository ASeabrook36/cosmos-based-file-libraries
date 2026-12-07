import csv
import io
import zipfile

import openpyxl
from docx import Document

from demo.library_transfer.workspace_build import intake, intake_audit


def build(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    record = dict(source_id="test", path="task_123/" + name, bytes=len(data), sha256=intake.digest(data))
    doc = intake.extract_file(record, p)
    assert not doc["errors"]
    assert [a["id"] for a in doc["atoms"]] == [f"a{i + 1}" for i in range(len(doc["atoms"]))]
    assert all("task_123" not in a["text"] for a in doc["atoms"])
    assert intake_audit.verify_file(p, doc)["atoms"] == len(doc["atoms"])
    return doc


def test_source_text_and_fences(tmp_path):
    doc = build(
        tmp_path,
        "sample.md",
        b"# Pay\r\n\r\nRegion: North\r\n```\r\n# inert\r\n```\r\n| Column | Rate |\r\n"
        b"| --- | --- |\r\n| One | 9% |\r\n",
    )
    a = doc["atoms"]
    assert [i["kind"] for i in a[:6]] == ["heading", "key", "value", "code", "code", "code"]
    by_id = {i["id"]: i["text"].strip() for i in a}
    assert [by_id[i] for i in a[-1]["context"]] == ["# Pay", "Rate", "One"]


def test_raw_code_is_inert(tmp_path):
    doc = build(tmp_path, "never_run.py", b"raise RuntimeError('never call')\n# distinct\n")
    assert all(a["kind"] == "code" and not a["context"] for a in doc["atoms"])


def test_json_addresses_duplicate_fields_and_escaped_literal(tmp_path):
    doc = build(tmp_path, "doc.json", rb'{"a":[{"f":"q\u0061","f":2.00}],"\u0062":true}')
    a = doc["atoms"]
    assert [i["text"] for i in a] == ["a", "f", "qa", "f", "2.00", "b", "true"]
    assert a[2]["location"]["pointer"] == "/a/0/f" and a[2]["context"] != a[4]["context"]


def test_csv_multiline_preserves_physical_value(tmp_path):
    s = io.StringIO(newline="")
    csv.writer(s).writerows([["City", "Comment"], ["North", "line 1\nline 2"]])
    doc = build(tmp_path, "d.csv", s.getvalue().encode())
    assert doc["atoms"][-1]["context"] == [doc["atoms"][1]["id"], doc["atoms"][2]["id"]]


def test_xlsx_real_table_and_unrelated_later_row(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Original"
    for row in [["Part", "Quantity"], ["A", 4], ["B", 6], [], ["Other", "Text"]]:
        ws.append(row)
    ws.auto_filter.ref = "A1:B3"
    ws["C8"] = "=B3*2"
    f = io.BytesIO()
    wb.save(f)
    doc = build(tmp_path, "example.xlsx", f.getvalue())
    by_pos = {a["location"].get("cell"): a for a in doc["atoms"]}
    assert by_pos["B1"]["id"] in by_pos["B3"]["context"]
    assert by_pos["B1"]["id"] not in by_pos["B5"]["context"]
    assert by_pos["C8"]["text"] == "=B3*2" and not by_pos["C8"]["location"]["cached"]


def test_native_word_source_heading_and_table_coordinates(tmp_path):
    w = Document()
    w.add_heading("Terms", 1)
    w.add_paragraph("Actual paragraph.")
    table = w.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Code"
    table.cell(0, 1).text = "C1"
    b = io.BytesIO()
    w.save(b)
    p = build(tmp_path, "example.docx", b.getvalue())
    a = p["atoms"]
    assert a[1]["context"] == [a[0]["id"]]
    assert (a[-1]["location"]["row"], a[-1]["location"]["column"]) == (1, 2)


def test_package_without_slide_body_retains_original(tmp_path):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    d = build(tmp_path, "stub.ppt", b.getvalue())
    assert d["status"] == "opaque" and not d["atoms"] and d["notes"]


def test_manifest_revision_mismatch(tmp_path):
    import pytest

    f = tmp_path / "x.txt"
    f.write_text("x")
    with pytest.raises(ValueError, match="digest/length"):
        intake.extract_file(dict(source_id="x", path="x", bytes=1, sha256="fake"), f)
