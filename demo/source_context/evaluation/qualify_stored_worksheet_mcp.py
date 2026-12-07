"""Qualify the optional six-workbook point-read transport against the native XLSX and original cell reader."""

import argparse
import hashlib
import json
import math
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median

from benchmark_worksheet_store import FOLDERS, native_evidence

from fli_demo.context_projection_records import packed
from fli_demo.file_library_import import build
from fli_demo.section_mcp import PROTOCOL
from fli_demo.tabular_library_mcp import TabularServer
from fli_demo.worksheet_cells_mcp import CellServer
from fli_demo.worksheet_store import WorksheetStore

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parents[1]
EXACT = "read_worksheet_cells"
DEMO_BOOK = "census25-chg.xlsx.md"
DEMO_QUERY = "In census25-chg.xlsx, which annual and cumulative population change numbers are printed for South Dakota?"
CONTROL = "What does the staff handbook say about reimbursement vouchers?"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def packet_sha(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


def requests(config, calls):
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "source-qualification", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list", "params": {}},
        *[
            {"id": 3 + i, "method": "tools/call", "params": {"name": tool, "arguments": args}}
            for i, (tool, args) in enumerate(calls)
        ],
    ]
    cmd = [config["command"], *config["args"]]
    done = subprocess.run(
        cmd,
        text=True,
        input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
        capture_output=True,
        check=True,
        timeout=120,
    )
    assert not done.stderr
    out = [json.loads(line) for line in done.stdout.splitlines()]
    assert [r["id"] for r in out] == list(range(1, 3 + len(calls)))
    assert out[0]["result"]["protocolVersion"] == PROTOCOL
    tools = out[1]["result"]["tools"]
    packets = []
    for r in out[2:]:
        result = r["result"]
        assert not result["isError"], result
        packet = result["structuredContent"]
        assert packet == json.loads(result["content"][0]["text"])
        packets.append(packet)
    return tools, packets


def config(folder, database):
    raw = subprocess.check_output(
        [
            sys.executable,
            str(HERE / "ask.py"),
            str(folder),
            "--worksheet-store",
            str(database),
            "--worksheet-library",
            "census",
            "--client-config",
        ],
        text=True,
    )
    return json.loads(raw)["mcpServers"]["file-library"]


def rpc(proc, seq, method, params):
    msg = {"jsonrpc": "2.0", "method": method, "params": params}
    if seq is not None:
        msg["id"] = seq
    proc.stdin.write(json.dumps(msg, separators=(",", ":")).encode() + b"\n")
    proc.stdin.flush()
    if seq is None:
        return None, 0
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        if not selector.select(15):
            raise TimeoutError("No response from the local MCP reader")
    line = proc.stdout.readline()
    reply = json.loads(line)
    assert reply["id"] == seq and "error" not in reply
    return reply["result"], len(line)


def request_timing(commands, args, reference):
    """Compare real local stdio. The process setup/discovery check is part of each cold observation."""
    metrics = {name: {field: [] for field in ("freshMs", "warmMs", "responseLineBytes")} for name in commands}
    for repeat in range(4):
        names = list(commands)
        for name in names if repeat % 2 == 0 else reversed(names):
            start = time.perf_counter_ns()
            proc = subprocess.Popen(
                commands[name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            )
            try:
                rpc(
                    proc,
                    1,
                    "initialize",
                    {
                        "protocolVersion": PROTOCOL,
                        "clientInfo": {"name": "latency", "version": "1"},
                        "capabilities": {},
                    },
                )
                rpc(proc, None, "notifications/initialized", {})
                rpc(proc, 2, "tools/list", {})
                for i in range(21):
                    begin = start if i == 0 else time.perf_counter_ns()
                    obj, size = rpc(proc, i + 3, "tools/call", {"name": EXACT, "arguments": args})
                    took_ms = (time.perf_counter_ns() - begin) / 1e6
                    result = obj["structuredContent"]
                    assert json.loads(obj["content"][0]["text"]) == result
                    assert {k: v for k, v in result.items() if k != "worksheetStore"} == reference
                    metrics[name]["freshMs" if i == 0 else "warmMs"].append(took_ms)
                    metrics[name]["responseLineBytes"].append(size)
            finally:
                proc.stdin.close()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()
    return {
        name: {
            key: {
                "samples": len(v),
                "p50": round(median(v), 3),
                "p95": round(sorted(v)[math.ceil(0.95 * len(v)) - 1], 3),
            }
            for key, v in rows.items()
        }
        for name, rows in metrics.items()
    }


def run(work, existing):
    originals, library = work / "originals", work / "census"
    originals.mkdir()
    native = {}
    for folder in FOLDERS:
        for path in sorted((folder / "originals").glob("*.xlsx")):
            native[path.name + ".md"] = native_evidence(path)
            shutil.copyfile(path, originals / path.name)
    build(originals, library)
    database = existing or work / "shared.sqlite"
    if not existing:
        store = WorksheetStore.create(database, "shared", "census")
        try:
            for path in sorted(originals.iterdir()):
                store.publish(path)
        finally:
            store.close()
    expected = CellServer(library / "corpus")
    baseline = TabularServer(library / "corpus", "tabular")
    rows = [(doc, label) for doc, (groups, _, _, _) in sorted(native.items()) for label in sorted(groups)]
    calls = [(EXACT, {"row": label, "workbooks": [doc]}) for doc, label in rows]
    example = {"row": "South Dakota", "workbooks": [DEMO_BOOK], "columns": ["P", "R"]}
    earlier = {**example, "workbooks": ["NST-EST2023-CHG.xlsx.md"]}
    calls += [
        (EXACT, example),
        (EXACT, example),
        ("search_passages", {"query": DEMO_QUERY}),
        ("search_passages", {"query": CONTROL}),
        (EXACT, {"row": "Unknown destination", "workbooks": [DEMO_BOOK]}),
        (EXACT, earlier),
    ]
    tools, packets = requests(config(library, database), calls)
    registry = next(t for t in tools if t["name"] == EXACT)
    assert registry["inputSchema"]["properties"]["workbooks"]["items"]["enum"] == sorted(native)
    verified = Counter()
    reads = Counter()
    cells_sha = hashlib.sha256()
    source_sha = hashlib.sha256()
    per_book = {}
    for (doc, label), (tool, args), packet in zip(rows, calls[: len(rows)], packets[: len(rows)], strict=True):
        older = expected.call(tool, args)
        verdict = {k: v for k, v in packet.items() if k != "worksheetStore"}
        assert verdict == older
        groups, context, src, _ = native[doc]
        meta = packet["worksheetStore"]
        assert meta["source"] == src and meta["context"] == context
        assert len(groups[label]) == 1 and packet["nextOffset"] is None
        row = groups[label][0]
        key = row["rowLabel"]["address"]
        values = {v["address"]: v for v in row["values"].values() if v["address"] != key}
        assert len(values) == len(packet["cells"])
        for cell in packet["cells"]:
            entry = values[cell["cell"]]
            assert cell["value"] == entry["value"] and cell["row"] == row["rowLabel"]["value"]
            assert list(zip(cell["headerCells"], cell["headers"], strict=True)) == [
                (v["range"], v["text"]) for v in entry["headerPath"]
            ]
        data = (library / "corpus" / doc).read_bytes()
        lines = data.decode().splitlines(keepends=True)
        for src_range in packet["sources"]:
            assert src_range["source_sha256"] == digest(data)
            assert src_range["text"] == "".join(lines[src_range["start_line"] - 1 : src_range["end_line"]])
        proof = per_book.setdefault(
            doc,
            {
                "rowLookups": 0,
                "valueCells": 0,
                "nativeSHA256": src["workbookSHA256"],
                "snapshotSHA256": src["sourceSHA256"],
                "generation": meta["revision"],
            },
        )
        proof["rowLookups"] += 1
        proof["valueCells"] += len(values)
        verified.update(rowLookups=1, rowLabelCells=1, valueCells=len(values), exactSourceRanges=len(packet["sources"]))
        reads.update(meta["pointReads"])
        cells_sha.update(bytes.fromhex(packet_sha(packet["cells"])))
        source_sha.update(bytes.fromhex(packet_sha(older)))
    selected, repeat, natural, unrelated, missing, previous = packets[len(rows) :]
    assert selected == repeat
    assert {k: v for k, v in selected.items() if k != "worksheetStore"} == expected.call(EXACT, example)
    assert [(c["cell"], c["value"]) for c in selected["cells"]] == [("P52", "7984"), ("R52", "48438")]
    assert [(c["cell"], c["value"]) for c in previous["cells"]] == [("P52", "29"), ("R52", "21")]
    assert {k: v for k, v in previous.items() if k != "worksheetStore"} == expected.call(EXACT, earlier)
    old = baseline.call("search_passages", {"query": DEMO_QUERY})
    assert {k: v for k, v in natural.items() if k != "storedWorksheet"} == old
    assert [c for c in natural["storedWorksheet"]["cells"] if c["cell"] in {"P52", "R52"}] == selected["cells"]
    assert unrelated == baseline.call("search_passages", {"query": CONTROL})
    assert (
        not missing["cells"]
        and not missing["sources"]
        and missing["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1}
    )
    # Exercise a distinct real stdio process pointed at identical raw originals and its cold header cache.
    _, first = requests(config(originals, database), [(EXACT, example), (EXACT, example)])
    for a in first:
        assert {k: v for k, v in a.items() if k != "worksheetStore"} == expected.call(EXACT, example)
    assert first[0]["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1, "headers": 1}
    assert first[1]["worksheetStore"]["pointReads"] == {"active": 1, "rows": 1}
    historical_file = ROOT / "records/local-context-worksheet-cells-20261203.json"
    historical = json.loads(historical_file.read_bytes())
    observed = [call for trial in historical["trials"] for call in trial["calls"] if call["tool"] == EXACT]
    single = [call for call in observed if len(call["arguments"].get("workbooks", [])) == 1]
    _, replayed = requests(config(library, database), [(EXACT, call["arguments"]) for call in single])
    for receipt, replay in zip(single, replayed, strict=True):
        core = {k: v for k, v in replay.items() if k != "worksheetStore"}
        assert packet_sha(core) == receipt["packetSHA256"]
        assert core["cells"] == receipt["cells"]
    old_layout_file = ROOT / "records/local-census-worksheet-store-20261203.json"
    old_layout = json.loads(old_layout_file.read_bytes())
    native_set = hashlib.sha256()
    for doc, (groups, context, src, _) in native.items():
        for key in sorted(groups):
            raw = {"revision": per_book[doc]["generation"], "source": src, "context": context, "matches": groups[key]}
            native_set.update(packed(raw).encode())
    assert native_set.hexdigest() == old_layout["verification"]["identicalReconstructedPacketSHA256"]
    cfg = config(library, database)
    timing = request_timing(
        {
            "originalCellServer": [
                sys.executable,
                "-m",
                "fli_demo.worksheet_cells_mcp",
                "--corpus",
                str(library / "corpus"),
            ],
            "genericAskWithStore": [cfg["command"], *cfg["args"]],
        },
        example,
        expected.call(EXACT, example),
    )
    baseline.library.db.close()
    baseline.grid.db.close()
    expected.library.db.close()
    return {
        "schema": "fli.stored-worksheet-stdio-qualification.v1",
        "originalFiles": len(native),
        "stdioMethods": ["initialize", "notifications/initialized", "tools/list", "tools/call"],
        "readOnlyTool": registry["annotations"],
        "allPublishedRowsThroughRealStdio": dict(verified),
        "nativeCellsIncludingPrintedRowLabels": verified["valueCells"] + verified["rowLabelCells"],
        "pointReadsDuringCompleteRowSweep": dict(reads),
        "books": per_book,
        "exactSameCorePacketAsCellServer": {"count": len(rows), "orderedPacketSHA256": source_sha.hexdigest()},
        "orderedCellViewsSHA256": cells_sha.hexdigest(),
        "frozenNativeLayoutReplay": {
            "recordSHA256": digest(old_layout_file.read_bytes()),
            "all342NativePacketsOrderedSHA256": native_set.hexdigest(),
        },
        "priorActualAgentCellCalls": {
            "recordSHA256": digest(historical_file.read_bytes()),
            "totalCalls": len(observed),
            "oneWorkbookCoreHashesExactlyReproduced": len(single),
            "multiWorkbookCallsOutsideSingleWorkbookContract": len(observed) - len(single),
            "replayedCoreSHA256": [call["packetSHA256"] for call in single],
        },
        "pointReadsInclude": (
            "SQLite logical items. Corpus manifest checks, ordinary index startup and in-memory "
            "source validation are outside the point-read count."
        ),
        "southDakota": {
            "request": example,
            "cells": selected["cells"],
            "context": selected["worksheetStore"]["context"],
            "sourceCitations": [r["citation"] for r in selected["sources"]],
            "cold": first[0]["worksheetStore"]["pointReads"],
            "warm": first[1]["worksheetStore"]["pointReads"],
            "explicitCorePacketSHA256": packet_sha({k: v for k, v in selected.items() if k != "worksheetStore"}),
            "naturalSourcesUnchangedSHA256": packet_sha(old["sources"]),
            "naturalPacketWithoutAttachmentSHA256": packet_sha(old),
            "optInNaturalPacketSHA256": packet_sha(natural),
            "unrelatedEntirePacketSHA256": packet_sha(unrelated),
        },
        "sameAddressesInVintage2023": {
            "request": earlier,
            "cells": previous["cells"],
            "context": previous["worksheetStore"]["context"],
        },
        "missingRowPointReads": missing["worksheetStore"]["pointReads"],
        "codeSHA256": {
            str(p.relative_to(ROOT)): digest(p.read_bytes())
            for p in [
                HERE / "ask.py",
                ROOT / "src/fli_demo/stored_worksheet_reader.py",
                ROOT / "src/fli_demo/worksheet_store.py",
                ROOT / "src/fli_demo/named_table_scopes.py",
                ROOT / "src/fli_demo/worksheet_cells_mcp.py",
                ROOT / "src/fli_demo/worksheet_grid.py",
                ROOT / "src/fli_demo/file_library_import.py",
                ROOT / "src/fli_demo/tabular_library_mcp.py",
                HERE / "evaluation/benchmark_worksheet_store.py",
                Path(__file__).resolve(),
            ]
        },
        "localStdioTiming": {
            "query": example,
            "interleaving": (
                "Four paired process starts in alternating order. Each makes one cold and twenty warm calls."
            ),
            "freshIncludes": "Process startup, initialize, tool discovery and first exact cell request.",
            "warmIncludes": "A complete local JSON-RPC exchange with one exact selected row and two columns.",
            "comparison": (
                "The original cell-only server loads its worksheet reader. "
                "The generic demo verifies and initializes the full multi-tool library. "
                "Measurements are from one shared machine without model requests."
            ),
            "methods": timing,
        },
        "providerCalls": 0,
        "azureCalls": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--database", type=Path, help="Existing shared six-workbook store; omit to build one in temp storage"
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="fli-stored-mcp-check-") as tmp:
        receipt = run(Path(tmp), a.database.resolve() if a.database else None)
    a.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(receipt["allPublishedRowsThroughRealStdio"])
