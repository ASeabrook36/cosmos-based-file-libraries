"""Relocate the portable MCP tool, check its actual stdio answers against six native Census workbooks."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from benchmark_worksheet_store import FOLDERS, native_evidence

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / "demo/source_context/standalone_store"
DB = ROOT / "output/worksheet-cells.sqlite"
RECORDS = ROOT / "records"
EXPORT = RECORDS / "local-census-standalone-store-20261203.json"
PREVIOUS = RECORDS / "local-census-stored-worksheet-mcp-20261203.json"
OUTPUT = RECORDS / "local-census-portable-worksheet-mcp-20261203.json"
EXAMPLE = "census25-chg.xlsx"
TOOL = "read_worksheet_cells"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sha(path):
    return digest(path.read_bytes())


def stable(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def req(i, method, params=None):
    msg = {"jsonrpc": "2.0", "method": method}
    if i is not None:
        msg["id"] = i
    if params is not None:
        msg["params"] = params
    return msg


def call(i, args):
    return req(i, "tools/call", {"name": TOOL, "arguments": args})


def run(tmp, server_python):
    dist = tmp / "shared files" / "storage"
    dist.mkdir(parents=True)
    cwd = tmp / "unrelated"
    cwd.mkdir()
    for name in ("mcp_reader.py", "south-dakota.sql", "verify_store.py"):
        shutil.copyfile(ASSETS / name, dist / name)
    shutil.copyfile(EXPORT, dist / "receipt.json")
    shutil.copyfile(DB, dist / DB.name)
    for file in dist.iterdir():
        file.chmod(0o444)
    initial = {p.name: sha(p) for p in dist.iterdir()}
    config = json.loads(
        subprocess.check_output(
            [server_python, "-I", "-S", str(dist / "mcp_reader.py"), "--client-config"], cwd=cwd, timeout=5
        )
    )["mcpServers"]["worksheet-cells"]
    command = [config["command"], *config["args"]]
    assert command[1:] == ["-I", "-S", str(dist / "mcp_reader.py")]
    init = {
        "protocolVersion": "2025-06-18",
        "clientInfo": {"name": "qualification", "version": "1"},
        "capabilities": {},
    }
    base = {"workbook": EXAMPLE, "row": "South Dakota", "columns": ["P", "R"]}
    start = [
        req(0, "tools/list"),
        req(1, "initialize", {}),
        req(2, "initialize", init),
        call(3, base),
        req(None, "notifications/initialized"),
        req(4, "tools/list"),
        req(5, "ping"),
        req(6, "tools/no-such-method"),
        req(7, "tools/call", {"name": "other", "arguments": {}}),
        req(8, "initialize", init),
        req(9, "tools/call", []),
        req(10, "tools/call", {"name": TOOL, "arguments": []}),
        req(11, "ping", {}),
    ]
    start[-1]["id"] = {}
    invalid = [
        {},
        {**base, "workbook": "census"},
        {**base, "workbook": ["census25-chg.xlsx", "census24-chg.xlsx"]},
        {**base, "workbook": "../census25-chg.xlsx"},
        {**base, "row": "..."},
        {**base, "row": "x" * 161},
        {**base, "columns": []},
        {**base, "columns": ["R", "R"]},
        {**base, "columns": ["ZZZ"]},
        {**base, "columns": ["p"]},
        {**base, "columns": [1]},
        {**base, "unrecognized": True},
    ]
    requests = start + [call(20 + i, args) for i, args in enumerate(invalid)]
    requests += [
        call(40, {**base, "row": "Absent geography"}),
        call(41, {**base, "row": "Dakota"}),
        call(42, base),
        call(43, {**base, "columns": ["R", "P", "A"]}),
        call(44, {**base, "workbook": "NST-EST2023-CHG.xlsx"}),
    ]
    source = {p.name: native_evidence(p) for d in FOLDERS for p in (d / "originals").glob("*.xlsx")}
    cases = [(book, row) for book in sorted(source) for row in sorted(source[book][0])]
    requests += [call(100 + i, {"workbook": book, "row": row}) for i, (book, row) in enumerate(cases)]
    wire = b"broken JSON\n[]\n" + b"x" * 70000 + b"\n" + b"".join(stable(msg) + b"\n" for msg in requests)
    process = subprocess.run(command, cwd=cwd, input=wire, capture_output=True, check=True, timeout=30)
    assert not process.stderr
    output = [json.loads(line) for line in process.stdout.splitlines()]
    assert len(output) == len(requests) + 2
    assert [o["error"]["code"] for o in output[:3]] == [-32700, -32600, -32600]
    assert "64 KiB" in output[2]["error"]["message"]
    assert all(o.get("jsonrpc") == "2.0" for o in output)
    assert next(o for o in output[3:] if o["id"] is None)["error"]["code"] == -32600
    lookup = {o["id"]: o for o in output if o["id"] is not None}
    assert [lookup[i]["error"]["code"] for i in (0, 1, 3, 6, 7, 8, 9)] == [
        -32002,
        -32602,
        -32002,
        -32601,
        -32602,
        -32600,
        -32602,
    ]
    assert lookup[2]["result"]["protocolVersion"] == "2025-06-18" and lookup[5]["result"] == {}
    assert lookup[10]["result"]["isError"]
    advertised = lookup[4]["result"]["tools"]
    assert len(advertised) == 1 and advertised[0]["name"] == TOOL
    assert advertised[0]["inputSchema"]["properties"]["workbook"]["enum"] == sorted(source)
    assert all(lookup[i]["result"]["isError"] for i in range(20, 20 + len(invalid)))

    def packet(i):
        res = lookup[i]["result"]
        data = res["structuredContent"]
        assert len(res["content"]) == 1 and json.loads(res["content"][0]["text"]) == data
        return data

    for i in (40, 41):
        data = packet(i)
        assert data["matchingRows"] == 0 and not data["cells"] and not data["context"]
    demo = packet(42)
    assert [(c["cell"], c["value"]) for c in demo["cells"]] == [("P52", "7984"), ("R52", "48438")]
    selection = packet(43)
    assert [(c["cell"], c["value"]) for c in selection["cells"]] == [
        ("R52", "48438"),
        ("P52", "7984"),
        ("A52", ".South Dakota"),
    ]
    assert [c["value"] for c in packet(44)["cells"]] == ["29", "21"]
    audits = {}
    core = hashlib.sha256()
    revisions = json.loads(EXPORT.read_bytes())["verifiedExport"]["workbooks"]
    for i, (book, row) in enumerate(cases, 100):
        data = packet(i)
        groups, ctx, src, _ = source[book]
        assert len(groups[row]) == data["matchingRows"] == 1
        original = groups[row][0]
        assert data["source"] == src and data["context"] == ctx
        assert data["revision"] == revisions[book]["revision"] and data["rowLabel"] == original["rowLabel"]
        cells = data["cells"]
        expected = [v for v in original["values"].values() if v["address"] != data["rowLabel"]["address"]]
        assert len(expected) == len(cells)
        for c, value in zip(cells, expected, strict=True):
            assert c == {
                "workbook": src["snapshot"],
                "cell": value["address"],
                "row": original["rowLabel"]["value"],
                "value": value["value"],
                "headers": [h["text"] for h in value["headerPath"]],
                "headerCells": [h["range"] for h in value["headerPath"]],
                "citation": f"{src['snapshot']}:L{original['nativeRow']}",
            }
        core.update(hashlib.sha256(stable(cells)).digest())
        audit = audits.setdefault(book, {"rows": 0, "dataCells": 0, "nativeSHA256": src["workbookSHA256"]})
        audit["rows"] += 1
        audit["dataCells"] += len(cells)
    assert len(cases) == 342
    assert sum(v["dataCells"] for v in audits.values()) == 4389
    assert core.hexdigest() == json.loads(PREVIOUS.read_bytes())["orderedCellViewsSHA256"]
    assert initial == {p.name: sha(p) for p in dist.iterdir()}
    damaged = dist / DB.name
    damaged.chmod(0o600)
    with damaged.open("ab") as f:
        f.write(b"tampered")
    refusal = subprocess.run(command, cwd=cwd, input=b"", capture_output=True, timeout=5)
    assert refusal.returncode and b"checksum differs" in refusal.stderr and not refusal.stdout
    return {
        "schema": "portable.worksheet.mcp.qualification.v1",
        "transport": "Relocated read-only assets, generated stdio JSON-RPC config, unrelated cwd, Python -I -S",
        "verification": "Compared every returned row label, physical cell, value, ordered header ranges "
        "and text, title, release, source hashes and citations with the six original XLSX files and line projections.",
        "physicalRows": len(cases),
        "dataCells": 4389,
        "cellSlotsIncludingRowLabels": 4731,
        "orderedCellViewsSHA256": core.hexdigest(),
        "previousSourceRunSHA256": sha(PREVIOUS),
        "stdioMessagesIn": len(requests) + 3,
        "stdioMessagesOut": len(output),
        "rejectedArgumentCases": len(invalid) + 1,
        "missingOrPartialLabelControls": 2,
        "damagedExportRefused": True,
        "readOnlyFilesUnchanged": True,
        "assets": initial,
        "qualificationSHA256": sha(Path(__file__)),
        "workbooks": audits,
        "example": demo,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write the public qualification receipt")
    parser.add_argument("--server-python", default=sys.executable, help="Python 3.10+ executable for the relocated MCP")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        receipt = run(Path(tmp).resolve(), args.server_python)
    if args.write:
        OUTPUT.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    else:
        assert receipt == json.loads(OUTPUT.read_bytes()), "Qualification differs from public receipt"
    print(f"Verified {receipt['physicalRows']} rows, {receipt['cellSlotsIncludingRowLabels']} native cells.")


if __name__ == "__main__":
    main()
