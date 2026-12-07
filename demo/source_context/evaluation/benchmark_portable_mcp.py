"""Measure a verified portable ZIP over interactive stdio. No model, networking or Azure services."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

from benchmark_worksheet_store import FOLDERS, native_evidence
from qualify_portable_worksheet_mcp import ROOT, TOOL, call, req, stable

ZIP_SHA = "d1fd44788459fc9043203ab031aeb1c6adde55d63a0e97031f98d5aa244046dd"
BOOKS = ("NST-EST2023-CHG.xlsx", "census25-chg.xlsx")
NAMES = ("South Dakota", "New York", "Ohio")
COLS = ("P", "R")
RECEIPT = ROOT / "records/local-census-portable-mcp-timing-20261203.json"
PHASE_SECONDS = 60
CADENCE = 0.25


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def summary(values):
    return {
        "n": len(values),
        "median": round(statistics.median(values), 4),
        "p95": round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 4),
    }


def fixture(dist, archive):
    assert sha(archive.read_bytes()) == ZIP_SHA
    with ZipFile(archive) as z:
        for name in ("mcp_reader.py", "verify_store.py", "south-dakota.sql", "receipt.json", "worksheet-cells.sqlite"):
            path = dist / name
            path.write_bytes(z.read("storage/" + name))
            path.chmod(0o444)
    cmd = [sys.executable, "-I", "-S", str(dist / "mcp_reader.py"), "--client-config"]
    config = json.loads(subprocess.check_output(cmd, cwd=dist.parent))["mcpServers"]["worksheet-cells"]
    return [config["command"], *config["args"]]


def expected(dist):
    audited = json.loads((dist / "receipt.json").read_bytes())["verifiedExport"]["workbooks"]
    originals = {p.name: p for folder in FOLDERS for p in (folder / "originals").glob("*.xlsx")}
    by_case = {}
    for book in BOOKS:
        groups, context, source, _ = native_evidence(originals[book])
        for name in NAMES:
            group = groups[name.casefold()][0]
            row = group["nativeRow"]
            cite = f"{source['snapshot']}:L{row}"
            cells = []
            for col in COLS:
                origin = group["values"][col]
                cells.append(
                    {
                        "workbook": source["snapshot"],
                        "cell": origin["address"],
                        "headers": [h["text"] for h in origin["headerPath"]],
                        "headerCells": [h["range"] for h in origin["headerPath"]],
                        "row": group["rowLabel"]["value"],
                        "value": origin["value"],
                        "citation": cite,
                    }
                )
            payload = {
                "source": source,
                "revision": audited[book]["revision"],
                "citation": cite,
                "rowLabel": group["rowLabel"],
                "context": context,
                "cells": cells,
                "matchingRows": 1,
            }
            by_case[book, name] = sha(stable(payload))
    return by_case


class Client:
    def __init__(self, command, cwd):
        self.start = time.perf_counter()
        self.proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def exchange(self, message):
        data = stable(message) + b"\n"
        t = time.perf_counter()
        self.proc.stdin.write(data)
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        duration = (time.perf_counter() - t) * 1000
        assert line
        result = json.loads(line)
        assert result["id"] == message["id"]
        return result["result"], duration, len(line)

    def ready(self):
        meta = {
            "clientInfo": {"name": "local-timing", "version": "1"},
            "capabilities": {},
            "protocolVersion": "2025-06-18",
        }
        reply, _, _ = self.exchange(req(1, "initialize", meta))
        assert reply["protocolVersion"] == "2025-06-18"
        init_ms = (time.perf_counter() - self.start) * 1000
        self.proc.stdin.write(stable(req(None, "notifications/initialized")) + b"\n")
        reply, _, _ = self.exchange(req(2, "tools/list"))
        assert [t["name"] for t in reply["tools"]] == [TOOL]
        return init_ms

    def query(self, i, cases):
        book, name = BOOKS[i % 2], NAMES[(i // 2) % len(NAMES)]
        args = {"workbook": book, "row": name, "columns": list(COLS)}
        r, duration, size = self.exchange(call(3 + i, args))
        stop = time.perf_counter()
        payload = r["structuredContent"]
        assert sha(stable(payload)) == cases[book, name] and json.loads(r["content"][0]["text"]) == payload
        return duration, size, (stop - self.start) * 1000

    def close(self):
        self.proc.stdin.close()
        assert self.proc.wait(timeout=5) == 0
        self.proc.stdout.close()


def warm(command, cwd, cases, clients, seconds):
    barrier = threading.Barrier(clients)

    def measure(index):
        ms, sizes = [], []
        c = Client(command, cwd)
        try:
            c.ready()
            c.query(index, cases)
            barrier.wait(5)
            start = time.perf_counter()
            for i in range(round(seconds / CADENCE)):
                remaining = start + i * CADENCE - time.perf_counter()
                if remaining > 0:
                    time.sleep(remaining)
                duration, size, _ = c.query(i + index, cases)
                ms.append(duration)
                sizes.append(size)
        finally:
            c.close()
        return ms, sizes

    with ThreadPoolExecutor(max_workers=clients) as pool:
        data = list(pool.map(measure, range(clients)))
    return {
        "clients": clients,
        "secondsPerPhase": seconds,
        "targetRequestsPerSecondPerClient": 1 / CADENCE,
        "wireRoundTripMs": summary([n for times, _ in data for n in times]),
        "responseLineBytes": summary([n for _, sizes in data for n in sizes]),
        "perClientMs": [summary(times) for times, _ in data],
    }


def benchmark(args):
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        dist = Path(tmp, "relocated distribution").resolve()
        dist.mkdir()
        command = fixture(dist, args.zip)
        cases = expected(dist)
        init, first, inputs = [], [], []
        for i in range(24):
            client = Client(command, dist.parent)
            try:
                init.append(client.ready())
                _, size, ms = client.query(i, cases)
                first.append(ms)
                inputs.append(size)
            finally:
                client.close()
        # Time the exact verifier called by Reader.__init__ in one local Python process.
        # Import and interpreter startup are outside the interval. Rerun the full snapshot checks each time.
        verify_cmd = """
import json,runpy,sys,time
from pathlib import Path
folder=Path(sys.argv[1])
scope=runpy.run_path(str(folder / "mcp_reader.py"))
times=[]
for i in range(24):
    start=time.perf_counter()
    reader=scope['Reader'](folder)
    times.append((time.perf_counter()-start)*1000)
    reader.db.close()
print(json.dumps(times))
"""
        validation = json.loads(
            subprocess.check_output([command[0], "-I", "-S", "-c", verify_cmd, str(dist)], cwd=dist.parent)
        )
        phases = [warm(command, dist.parent, cases, clients, args.seconds) for clients in (1, 4)]
        receipt = {
            "schema": "portable.worksheet.mcp.timing.v1",
            "zipSHA256": ZIP_SHA,
            "scriptSHA256": sha(Path(__file__).read_bytes()),
            "serverSHA256": sha((dist / "mcp_reader.py").read_bytes()),
            "databaseBytes": (dist / "worksheet-cells.sqlite").stat().st_size,
            "environment": {
                "kernel": platform.system(),
                "architecture": platform.machine(),
                "python": platform.python_version(),
            },
            "coldNewProcessOsCacheUncontrolled": {
                "spawnThroughInitializeMs": summary(init),
                "spawnInitializeListThroughFirstTwoCellReplyMs": summary(first),
                "responseLineBytes": summary(inputs),
                "inProcessVerifiedDatabaseOpenOnlyMs": summary(validation),
            },
            "warm": phases,
            "nativePayloadSHA256": {f"{b}/{n}": s for (b, n), s in sorted(cases.items())},
            "verification": "Each result, including both cell values, ordered header paths and ranges, title, release, "
            "citation, native hashes, generation and row, was checked against its original XLSX and audited export. "
            "Both MCP response representations agreed.",
            "allMeasuredToolCalls": len(first) + sum(v["wireRoundTripMs"]["n"] for v in phases),
            "elapsedSeconds": round(time.perf_counter() - t0, 3),
            "limits": "One Mac, uncontrolled page cache, four low-rate clients at most. Wire latency spans "
            "request write/flush through newline received; client verification and parsing excluded. Cold first reply "
            "includes launch, initialization, tool discovery and one two-cell read. Verified open includes checksum, "
            "integrity and record checks plus opening SQLite. No model inference, network, cloud or Azure accounting.",
        }
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--zip", type=Path, default=ROOT / "output/file-library-demo.zip")
    p.add_argument("--seconds", type=int, default=PHASE_SECONDS)
    p.add_argument("--output", type=Path, help="Optional output path for this machine's measurements")
    args = p.parse_args()
    if not 1 <= args.seconds <= 90:
        p.error("--seconds must be between 1 and 90 per warm phase")
    result = benchmark(args)
    payload = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload)
    print(payload, end="")
