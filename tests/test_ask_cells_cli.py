"""Exercise the folder launcher through its CLI and its emitted MCP configuration."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from fli_demo.file_library_import import build
from fli_demo.section_mcp import PROTOCOL

CLI = Path(__file__).resolve().parents[1] / "demo/source_context/ask_cells.py"
QUESTION = "How many displays did the West Gallery open on July 8, 2025?"


@pytest.fixture
def sources(tmp_path):
    folder = tmp_path / "source files"
    folder.mkdir()
    (folder / "visits.md").write_text("# Lobby visits\nThe lobby opens to visitors at nine.\n")
    book = Workbook()
    sheet = book.active
    sheet.title = "Floor checks"
    for area, content in [
        ("A1:E1", "Row headers in column A and column headers in rows 3 through 4"),
        ("A2:E2", "Exhibition displays by gallery"),
        ("B3:C3", "July 8, 2024"),
        ("D3:E3", "July 8, 2025"),
        ("A3:A4", "Gallery"),
        ("A14:E14", "Publication date: August 8, 2025"),
    ]:
        sheet.merge_cells(area)
        sheet[area.split(":")[0]] = content
    for n, label in enumerate(["Opened displays", "Closed displays"] * 2, start=2):
        sheet.cell(4, n, label)
    for n, value in enumerate(["West Gallery", 8, 4, 13, 2], start=1):
        sheet.cell(12, n, value)
    book.save(folder / "Gallery counts.xlsx")
    book.close()
    return folder


def cli(folder, *args, ok=True):
    return subprocess.run(
        [sys.executable, str(CLI), str(folder), *args],
        check=ok,
        cwd=folder.parent,
        capture_output=True,
        text=True,
        timeout=15,
    )


def hints(packet):
    return [v for s in packet["sources"] for v in s.get("valuesUnderRequestedDates", [])]


def rpc(rid, method, params):
    return json.dumps({"jsonrpc": "2.0", "method": method, "params": params, **({"id": rid} if rid else {})})


@pytest.mark.parametrize("published", [False, True], ids=["originals", "published-corpus"])
def test_raw_and_published_folders_over_stdio(tmp_path, sources, published):
    if published:
        library = tmp_path / "published library"
        build(sources, library)
        folder, extra = library / "corpus", ["--originals", str(sources)]
    else:
        folder, extra = sources, []
    packet = json.loads(cli(folder, QUESTION, "--json", *extra).stdout)
    cell = next(h for h in hints(packet) if h["cell"] == "D12")
    assert cell["value"] == "13" and cell["printedHeaders"] == ["July 8, 2025", "Opened displays"]
    assert "July 8, 2025 / Opened displays" in cli(folder, QUESTION, *extra).stdout
    config = json.loads(cli(folder, "--client-config", *extra).stdout)["mcpServers"]["workbook-citations"]
    reqs = [
        rpc(
            1,
            "initialize",
            {"protocolVersion": PROTOCOL, "clientInfo": {"name": "test", "version": "1"}, "capabilities": {}},
        ),
        rpc(None, "notifications/initialized", {}),
        rpc(2, "tools/list", {}),
        rpc(3, "tools/call", {"name": "search_passages", "arguments": {"query": QUESTION}}),
        rpc(4, "tools/call", {"name": "resolve_cell_citation", "arguments": {"citation": cell["citation"]}}),
    ]
    run = subprocess.run(
        [config["command"], *config["args"]],
        input="\n".join(reqs) + "\n",
        cwd=tmp_path,
        capture_output=True,
        check=True,
        text=True,
        timeout=15,
    )
    replies = [json.loads(line)["result"] for line in run.stdout.splitlines()]
    assert not run.stderr
    assert {t["name"] for t in replies[1]["tools"]} == {"search_passages", "resolve_cell_citation"}
    assert not replies[2]["isError"] and replies[2]["structuredContent"] == packet
    assert not replies[3]["isError"]
    receipt = replies[3]["structuredContent"]
    assert receipt["cell"] == ["D12", "13"] and receipt["row"] == ["A12", "West Gallery"]
    assert receipt["headers"] == [["D3:E3", "July 8, 2025"], ["D4", "Opened displays"]]
    assert ["A2:E2", "Exhibition displays by gallery"] in receipt["title"]
    assert ["A14:E14", "Publication date: August 8, 2025"] in receipt["release"]
    assert receipt["workbook"] == "Gallery counts.xlsx" and receipt["worksheet"] == "Floor checks"
    assert json.loads(cli(folder, QUESTION, "--resolve", cell["citation"], *extra).stdout) == receipt
    formatted = "【" + cell["citation"][1:-1] + "】"
    assert json.loads(cli(folder, QUESTION, "--resolve", formatted, *extra).stdout) == receipt


def test_readable_fallback_and_changed_original(tmp_path, sources):
    library = tmp_path / "published library"
    build(sources, library)
    packet = json.loads(cli(library, QUESTION, "--json").stdout)
    assert packet["sources"] and hints(packet) and all("citation" not in h for h in hints(packet))
    prose = json.loads(cli(sources, "When does the lobby open to visitors?", "--json").stdout)
    assert any("at nine" in s["text"] for s in prose["sources"])
    assert not hints(prose)
    workbook = sources / "Gallery counts.xlsx"
    book = load_workbook(workbook)
    book.active["D12"] = 55
    book.save(workbook)
    book.close()
    failed = cli(library, QUESTION, "--originals", str(sources), ok=False)
    assert failed.returncode == 2 and failed.stderr.strip() and not failed.stdout
