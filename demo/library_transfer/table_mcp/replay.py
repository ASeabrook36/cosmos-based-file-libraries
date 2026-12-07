"""Show a mixed original workbook, government Word table and prose over actual JSON-RPC stdio."""

import argparse
import itertools
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from openpyxl import load_workbook

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

CACHE = Path(tempfile.gettempdir()) / "library-original-table-mcp-vectors.sqlite"


@contextmanager
def client(directory, cache):
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.table_mcp.service",
            "--originals",
            str(directory),
            "--cache",
            str(cache),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    ids = itertools.count(1)

    def rpc(method, params, notification=False):
        req = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            req["id"] = next(ids)
        proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()
        if notification:
            return None
        response = json.loads(proc.stdout.readline())
        assert response["id"] == req["id"] and "error" not in response
        return response["result"]

    def call(name, **args):
        r = rpc("tools/call", dict(name=name, arguments=args))
        if r["isError"]:
            raise ValueError(r["content"][0]["text"])
        assert json.loads(r["content"][0]["text"]) == r["structuredContent"]
        return r["structuredContent"]

    try:
        rpc(
            "initialize",
            dict(protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="table-proof-demo", version="1")),
        )
        rpc("notifications/initialized", {}, True)
        yield call, [v["name"] for v in rpc("tools/list", {})["tools"]]
    finally:
        proc.stdin.close()
        proc.wait(timeout=40)
        proc.stdout.close()
        assert proc.returncode == 0


def resolved(call, search, filename, where=None):
    for hit in search["hits"]:
        for t in hit.get("tableCalculations", []):
            if hit["original"]["file"] == filename and (where is None or t["source"] == where):
                return t
    raise ValueError("Actual hit did not expose expected complete table")


def run(dest=None):
    sources = study.ROOT / "demo/table_citation_lab/native/originals"
    prose = study.ROOT / "demo/default_citation_trial/prose_check/source/pg7256.txt"
    with tempfile.TemporaryDirectory(prefix="library-table-call-") as tmp:
        root = Path(tmp)
        for p in [sources / "datasets.xlsx", sources / "breakdown.docx", prose]:
            shutil.copyfile(p, root / p.name)
        with client(root, CACHE) as (call, names):
            query = call("search_library", query="earthquake depth mag stations Richter Fiji quakes", max_tokens=900)
            offer = resolved(call, query, "datasets.xlsx", "quakes")
            col = offer["columns"].index("depth")
            expression = dict(op="countRows", filters=[dict(column=col, operator="gte", value="600")])
            result = call("calculate_table", table=offer["table"], revision=offer["revision"], expression=expression)
            # Check every accepted and rejected row against a second reading of the original physical sheet.
            workbook = load_workbook(root / "datasets.xlsx", read_only=True)
            try:
                actual = list(workbook["quakes"].values)
                expect = sum(row[col] >= 600 for row in actual[1:])
            finally:
                workbook.close()
            assert result["value"] == [str(expect)] and result["rows"] == dict(
                checked=len(actual) - 1, matched=expect, total=len(actual) - 1
            )
            pages = 0
            offset = 0
            received = []
            first = None
            while offset is not None:
                page = call("open_calculation", receipt=result["receipt"], offset=offset, limit=32)
                if first is None:
                    first = page
                assert len(page["events"]) <= 32
                received.extend(page["events"])
                offset = page["nextOffset"]
                pages += 1
            header = received[0]
            assert header == dict(kind="header", column=col, address="C1", value="depth")
            row_flags = [v for v in received if v["kind"] == "row"]
            operands = [v for v in received if v["kind"] == "operand"]
            assert len(row_flags) == len(operands) == len(actual) - 1
            for n, (row, operand) in enumerate(zip(row_flags, operands, strict=True), 2):
                assert (
                    row["firstCell"] == f"A{n}"
                    and operand["address"] == f"C{n}"
                    and int(operand["value"]) == actual[n - 1][col]
                )
                assert row["matched"] == (actual[n - 1][col] >= 600)
            word_hit = call(
                "search_library",
                query="M&IE Breakfast Lunch Dinner incidental First Last Day of Travel",
                max_tokens=900,
            )
            word = resolved(call, word_hit, "breakdown.docx")
            plan = dict(
                op="sum", column=word["columns"].index("Lunch"), filters=[dict(column=0, operator="gte", value="$80")]
            )
            word_result = call("calculate_table", table=word["table"], revision=word["revision"], expression=plan)
            proof = call("open_calculation", receipt=word_result["receipt"], limit=32)
            assert word_result["rows"] == dict(checked=5, matched=3, total=5) and word_result["unit"] == "$"
            vals = [v["value"] for v in proof["events"] if v["kind"] == "operand" and v["column"] == 2]
            assert word_result["value"] == [str(sum(int(s[1:]) for s in vals))] and len(vals) == 3
            story = call("search_library", query="adventure first chapter", document=prose.name + ".md", max_tokens=160)
            assert story["hits"] and not any("tableCalculations" in h for h in story["hits"])
            story_kinds = sorted({o["kind"] for h in story["hits"] for o in h["offers"]})
        # The receipt carries the verified expression and source identity across independent stdio sessions.
        with client(root, CACHE) as (call, _):
            assert call("open_calculation", receipt=result["receipt"], limit=32) == first
        out = dict(
            tools=names,
            workbook=dict(
                source=offer,
                calculation=result,
                openedEvents=len(received),
                readPages=pages,
                independentOriginalCount=expect,
                firstFiveEvents=received[:5],
                eventsByKind=dict(Counter(v["kind"] for v in received)),
                conventionalModelResultTokens=tokens(json.dumps(result, ensure_ascii=False, separators=(",", ":"))),
            ),
            word=dict(source=word, calculation=word_result, completeReceipt=proof),
            prose=dict(file=prose.name, choices=story_kinds),
            verifiedFreshProcessReopen=True,
        )
        if dest:
            study.write_once(dest, out)
        print(
            json.dumps(
                dict(
                    workbook=dict(
                        answer=result["value"], coverage=result["rows"], verifiedPhysicalEvents=len(received)
                    ),
                    word=dict(answer=word_result["value"], unit=word_result["unit"], coverage=word_result["rows"]),
                    proseChoices=story_kinds,
                    receiptReopensInFreshProcess=True,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--save", type=Path)
    run(cli.parse_args().save)
