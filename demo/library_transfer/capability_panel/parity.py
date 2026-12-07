"""Exercise the actual stdio read tool and verify identical outcomes behind every menu."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from demo.library_transfer.eval import study

from . import prepare, service


def check():
    out = prepare.OUT
    bank = study.read(out / "bank.json")["queries"]
    checked = []
    schema = None
    with tempfile.TemporaryDirectory() as temp:
        for q, item in bank.items():
            pairs = [(h, k) for h, ops in item["hits"].items() for k in ops]
            missing = [(h, k) for h, ops in item["hits"].items() for k in service.KINDS if k not in ops]
            first = next((p for p in pairs if p[1] == "table"), next((p for p in pairs if p[1] == "section"), pairs[0]))
            second = missing[0] if missing else next((p for p in pairs if p != first), first)
            for arm in (*service.ARMS, *service.SUPPLEMENT):
                folder = Path(temp) / (q + "-" + arm)
                folder.mkdir()
                ledger = folder / "source.jsonl"
                events = [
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
                selected = [first, second, first]
                for i, (h, k) in enumerate(selected, 3):
                    events.append(
                        {
                            "jsonrpc": "2.0",
                            "method": "tools/call",
                            "id": i,
                            "params": {"name": "read_source", "arguments": {"hit": h, "kind": k}},
                        }
                    )
                process = subprocess.run(
                    [
                        sys.executable,
                        str(prepare.HERE / "service.py"),
                        "proxy",
                        "--arm",
                        arm,
                        "--ledger",
                        str(ledger),
                        "--socket",
                        str(out / "bank.json"),
                    ],
                    cwd=temp,
                    input="".join(json.dumps(e) + "\n" for e in events),
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                reply = {v["id"]: v["result"] for v in map(json.loads, process.stdout.splitlines())}
                if schema is None:
                    schema = reply[2]
                assert reply[2] == schema and [t["name"] for t in schema["tools"]] == ["read_source"]
                assert not reply[3]["isError"] and reply[5]["isError"]
                for i, (h, k) in enumerate(selected[:2], 3):
                    exists = (h, k) in pairs and not (i == 4 and (h, k) == first)
                    assert reply[i]["isError"] == (not exists)
                    if exists:
                        actual = json.loads(reply[i]["content"][0]["text"])["text"]
                        assert actual == item["hits"][h][k]["packet"]["text"]
                checked.append(
                    {
                        "id": q,
                        "arm": arm,
                        "firstKind": first[1],
                        "secondAvailable": not reply[4]["isError"],
                        "thirdRejected": reply[5]["isError"],
                    }
                )
    study.write_once(
        out / "stdio-parity.json",
        {"bankSHA256": study.filehash(out / "bank.json"), "schema": schema, "checks": checked},
    )
    print("Verified stdio parity", len(checked), flush=True)


if __name__ == "__main__":
    check()
