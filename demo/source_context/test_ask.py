"""Exercise the one-command source comparison and its actual MCP stdio entry point."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from openpyxl import Workbook, load_workbook

from fli_demo.file_library_import import build
from fli_demo.indexed_library_mcp import IndexedServer
from fli_demo.section_mcp import PROTOCOL
from fli_demo.tabular_library_mcp import TabularServer

HERE = Path(__file__).resolve().parent
CLI = HERE / "ask.py"
KEY_QUERY = "What October amount is printed for ZIP 00137?"
CENSUS_QUERY = "In census24-pop.xlsx, give the July 1, 2021 resident population for New Hampshire."


def cli(folder, *args, cwd=None, check=True):
    return subprocess.run(
        [sys.executable, str(CLI), str(folder), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=45,
        check=check,
    )


def originals(tmp):
    src = tmp / "original library files"
    src.mkdir()
    (src / "notes.md").write_bytes(b"# Review notes\r\n\r\nPreserve leading zeroes in the dispatch register.\r\n")
    doc = Document()
    doc.add_heading("Peach routing policy", level=1)
    doc.add_paragraph("Peach parcels require a cedar stamp.")
    table = doc.add_table(rows=2, cols=2)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for rr, vals in zip(table.rows, [("Parcel", "Stamp"), ("Peach", "Cedar")], strict=True):
        for cell, val in zip(rr.cells, vals, strict=True):
            cell.text = val
    doc.save(src / "policy.docx")
    wb = Workbook()
    ws = wb.active
    ws.title = "Dispatch"
    ws.append(["Dispatch fees"])
    ws.append(["ZIP", "Destination", "October"])
    ws.append(["22831", "Elm", 84])
    ws.append(["00137", "Grove", 109])
    wb.save(src / "fees.xlsx")
    wb.close()
    return src


def fingerprint(folder):
    return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mode) for p in folder.iterdir()}


def test_raw_readonly_and_published_match_frozen_retrievers(tmp_path):
    src = originals(tmp_path)
    for file in src.iterdir():
        file.chmod(0o444)
    src.chmod(0o555)
    try:
        before = fingerprint(src)
        out = tmp_path / "published"
        build(src, out)
        original = json.loads(cli(src, KEY_QUERY, "--json", cwd=tmp_path).stdout)
        for path in [out, out / "corpus"]:
            assert original == json.loads(cli(path, KEY_QUERY, "--json", cwd=tmp_path).stdout)
        plain = IndexedServer(out / "corpus", "passages")
        rich = TabularServer(out / "corpus", "tabular")
        try:
            assert original["passages"] == plain.call("search_passages", {"query": KEY_QUERY})
            assert original["structured"] == rich.call("search_passages", {"query": KEY_QUERY})
        finally:
            plain.library.db.close()
            rich.library.db.close()
        sources = original["passages"]["sources"]
        assert sources and original["structured"]["sources"][: len(sources)] == sources
        (row,) = original["structured"]["indexedRows"]["rows"]
        for k, native, quoted in [
            ("rowCitation", "A4:C4", "| 00137 | Grove | 109 |"),
            ("columnsCitation", "A2:C2", "| ZIP | Destination | October |"),
        ]:
            key = row[k]
            (actual,) = original["nativeLocations"][key]
            assert (actual["file"], actual["sheet"], actual["range"]) == ("fees.xlsx", "Dispatch", native)
            assert actual["sha256"] == before["fees.xlsx"][0]
            assert original["matchingSourceText"][key] == quoted
        human = cli(src, KEY_QUERY, cwd=tmp_path).stdout
        for expected in [
            "Passage search",
            "Structure-aware search",
            "lookup_rows",
            "[fees.xlsx.md:",
            "1 matching row",
            "Dispatch!A4:C4",
            "| 00137 | Grove | 109 |",
        ]:
            assert expected in human
        assert original["sampledWorksheets"] == {}
        assert fingerprint(src) == before
    finally:
        src.chmod(0o755)
        for file in src.iterdir():
            file.chmod(0o644)


def mcp_exchange(command, args, requests, cwd):
    run = subprocess.run(
        [command, *args],
        cwd=cwd,
        input="".join(json.dumps(obj) + "\n" for obj in requests),
        text=True,
        capture_output=True,
        timeout=45,
        check=True,
    )
    assert not run.stderr
    return {response["id"]: response["result"] for line in run.stdout.splitlines() if (response := json.loads(line))}


@pytest.mark.parametrize("raw", [True, False], ids=["original-folder", "published-library"])
def test_config_runs_real_stdio_from_unrelated_directory(tmp_path, raw):
    src = originals(tmp_path)
    folder = src if raw else tmp_path / "library"
    if not raw:
        build(src, folder)
    config = json.loads(cli(folder, "--client-config", cwd=tmp_path).stdout)["mcpServers"]["file-library"]
    assert all(Path(v).is_absolute() for v in [config["command"], *config["args"][:2]])
    rich = json.loads(cli(folder, KEY_QUERY, "--json", cwd=tmp_path).stdout)["structured"]
    messages = [
        (
            1,
            "initialize",
            {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "local-smoke", "version": "1"}},
        ),
        (None, "notifications/initialized", {}),
        (2, "tools/list", {}),
        (3, "tools/call", {"name": "search_passages", "arguments": {"query": KEY_QUERY}}),
        (4, "tools/call", {"name": "lookup_rows", "arguments": {"field": "zip", "value": "00137"}}),
    ]
    replies = mcp_exchange(
        **config,
        cwd=tmp_path,
        requests=[
            {"jsonrpc": "2.0", "method": method, "params": params, **({"id": seq} if seq else {})}
            for seq, method, params in messages
        ],
    )
    assert sorted(replies) == [1, 2, 3, 4]
    assert replies[1]["protocolVersion"] == PROTOCOL
    assert {"search_passages", "open_section", "lookup_rows"} <= {t["name"] for t in replies[2]["tools"]}
    for seq in (3, 4):
        assert not replies[seq]["isError"]
        assert replies[seq]["structuredContent"] == json.loads(replies[seq]["content"][0]["text"])
    assert replies[3]["structuredContent"] == rich
    assert any("| 00137 | Grove | 109 |" in r["text"] for r in replies[4]["structuredContent"]["sources"])


def test_published_sample_and_declared_native_grid_coordinates(tmp_path):
    sample = cli(
        HERE / "libraries/native-travel", "Which place and October lodging amount are listed for ZIP 01840 in FY2026?"
    ).stdout
    assert "85 of 42,358 native data rows" in sample
    assert "Zip Code!A313:T313" in sample and "01840" in sample and "Andover" in sample
    original_folder = HERE / "libraries/census/originals"
    native = load_workbook(original_folder / "census24-pop.xlsx", read_only=True, data_only=True)
    try:
        ws = native["NST-EST2024-POP"]
        header, resident, date = ws["D4"].value, ws["D39"].value, ws["A68"].value
        assert int(header) == 2021 and resident == 1387677 and date == "Release Date: December 2024"
    finally:
        native.close()
    receipt = json.loads(cli(original_folder, CENSUS_QUERY, "--json", cwd=tmp_path).stdout)
    assert "search_worksheet" in receipt["tools"]
    coords = [loc for vv in receipt["nativeLocations"].values() for loc in vv if loc["file"] == "census24-pop.xlsx"]
    assert {"data", "header", "date", "title"} <= {c["role"] for c in coords}
    assert any("D39" in c["cellRanges"] and c["range"] == "A39:G39" for c in coords)
    assert any("D4" in c["cellRanges"] for c in coords)
    assert any("A68:G68" in c["cellRanges"] for c in coords)
    texts = [s["text"] for s in receipt["structured"]["sources"] if s["document"] == "census24-pop.xlsx.md"]
    for token in [f'D4="{header}"', f'D39="{resident}"', date]:
        assert any(token in text for text in texts)


def test_word_paragraph_and_table_coordinates(tmp_path):
    src = originals(tmp_path)
    q = "What does the peach routing policy say about peach parcels and cedar stamps?"
    result = cli(src, q).stdout
    assert "policy.docx / paragraph 1" in result
    assert "policy.docx / paragraph 2" in result
    assert "policy.docx / table 1, row 1" in result
    assert "policy.docx / table 1, row 2" in result


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("missing", "existing directory"),
        ("empty", "No supported originals"),
        ("unsupported", "Unsupported source entries"),
        ("broken-xlsx", "broken.xlsx"),
        ("changed-corpus", "source or coordinate map has changed"),
        ("changed-map", "source or coordinate map has changed"),
        ("extra-snapshot", "inventory differs"),
        ("nonquestion", "--json requires"),
    ],
)
def test_invalid_inputs_report_error_without_printing_a_result(tmp_path, kind, expected):
    src = tmp_path / "input"
    if kind != "missing":
        src.mkdir()
    if kind == "unsupported":
        (src / "draft.pdf").write_bytes(b"%PDF")
    if kind == "broken-xlsx":
        (src / "broken.xlsx").write_bytes(b"invalid")
    if kind in {"changed-corpus", "changed-map", "extra-snapshot"}:
        src = tmp_path / "published"
        build(originals(tmp_path), src)
        if kind == "changed-corpus":
            (src / "corpus/fees.xlsx.md").write_text("silently replaced")
        elif kind == "changed-map":
            (src / "provenance/fees.xlsx.md.json.gz").write_bytes(b"silently replaced")
        else:
            (src / "corpus/extra.md").write_text("extra")
    run = cli(src, *(["--json", "--serve"] if kind == "nonquestion" else [KEY_QUERY]), check=False)
    assert run.returncode == 2 and not run.stdout and expected in run.stderr and "Traceback" not in run.stderr
