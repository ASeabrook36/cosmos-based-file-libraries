"""Open both menus over real MCP stdio and compare the transmitted originals with the sealed source."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from demo.library_transfer.eval import study

from . import prepare, reader
from .ranges import Originals


def check():
    out = prepare.OUT
    _, qs = study.verify_seal(out)
    bank = study.read(out / "option-bank.json")
    orig = Originals(study.ROOT / bank["corpus"], bank["documents"])
    receipts = []
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for q in qs:
            for arm in reader.ARMS:
                info = bank["queries"][q]
                choices = info["arms"][arm]
                first = next(iter(choices))
                second = next(
                    k
                    for k, v in choices.items()
                    if k != first and v["cost"] + choices[first]["cost"] + info["openingTokens"] <= reader.CAP
                )
                ids = [first, first, second, first]
                records = [
                    {
                        "jsonrpc": "2.0",
                        "method": "initialize",
                        "id": 1,
                        "params": {
                            "protocolVersion": "2025-06-18",
                            "capabilities": {},
                            "clientInfo": {"name": "parity", "version": "1"},
                        },
                    },
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "method": "tools/list", "id": 2},
                ]
                records.extend(
                    {
                        "jsonrpc": "2.0",
                        "id": i + 3,
                        "method": "tools/call",
                        "params": {"name": "read_source", "arguments": {"option": opt}},
                    }
                    for i, opt in enumerate(ids)
                )
                folder = root / (q + "-" + arm)
                folder.mkdir()
                ledger = folder / "source.jsonl"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(prepare.HERE / "transport.py"),
                        "proxy",
                        "--socket",
                        str(out / "option-bank.json"),
                        "--arm",
                        arm,
                        "--ledger",
                        str(ledger),
                    ],
                    input="".join(json.dumps(r) + "\n" for r in records),
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                replies = {r["id"]: r for r in map(json.loads, result.stdout.splitlines())}
                assert [s["name"] for s in replies[2]["result"]["tools"]] == ["read_source"]
                for rid, option in ((3, first), (5, second)):
                    val = replies[rid]["result"]
                    expected = orig.view(info["document"], *choices[option]["range"])
                    assert not val.get("isError") and json.loads(val["content"][0]["text"])["text"] == expected["text"]
                assert replies[4]["result"]["isError"] and replies[6]["result"]["isError"]
                material = [json.loads(s) for s in ledger.read_text().splitlines()]
                assert [r["args"]["option"] for r in material] == [first, second]
                receipts.append(
                    {
                        "id": q,
                        "arm": arm,
                        "opened": [first, second],
                        "rejectedDuplicate": True,
                        "rejectedThird": True,
                        "originalHashes": [study.qc.digest(r["packet"]["text"].encode()) for r in material],
                    }
                )
    study.write_once(
        out / "mcp-parity.json",
        {"queries": len(qs), "checks": receipts, "freezeSHA256": study.filehash(out / "freeze.json")},
    )
    print("Verified stdio for", len(receipts), "paired query/arm combinations")


if __name__ == "__main__":
    check()
