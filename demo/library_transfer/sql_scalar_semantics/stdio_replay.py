"""Show row versus entity counts and reopen an original SQLite source in a new server process."""

import itertools
import json
import subprocess
import sys
from contextlib import contextmanager

from demo.library_transfer.eval import study
from demo.library_transfer.sql_table_transfer import prepare as old

from . import selection


@contextmanager
def client(path, table):
    proc = subprocess.Popen(
        [sys.executable, "-m", "demo.library_transfer.sql_scalar_semantics.service", str(path), table],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    count = itertools.count(1)

    def rpc(method, params, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            msg["id"] = next(count)
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if not notify:
            result = json.loads(proc.stdout.readline())
            assert result["id"] == msg["id"]
            return result["result"]

    def call(name, args):
        r = rpc("tools/call", {"name": name, "arguments": args})
        assert not r["isError"], r
        value = r["structuredContent"]
        assert json.loads(r["content"][0]["text"]) == value
        return value

    try:
        rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "verified-scalar-demo", "version": "1"},
            },
        )
        rpc("notifications/initialized", {}, True)
        yield call
    finally:
        proc.stdin.close()
        proc.wait(timeout=15)
        proc.stdout.close()
        assert proc.returncode == 0


def main():
    source = study.read(old.OUT / "selection.json")
    q = next(v for v in source["selected"] if v["id"] == "dev-486")
    path = old.CACHE / "spider-sql-transfer" / q["member"]
    filters = q["plan"]["filters"]
    with client(path, q["table"]) as call:
        meta = call("describe_table", {})
        choice = call("inspect_count_grain", dict(question=q["question"], filters=filters))
        assert choice["status"] == "two labelled counts" and choice["singleValue"] is None
        tally = choice["interpretations"]
        assert {k: v["value"] for k, v in tally.items()} == {"matching original records": 3, "distinct winner_id": 2}
        handle = tally["distinct winner_id"]["receipt"]
    with client(path, q["table"]) as call:
        offset = 0
        matches = []
        total = 0
        while offset is not None:
            page = call("open_scalar_receipt", dict(receipt=handle, offset=offset, limit=25))
            total += len(page["rows"])
            matches.extend(r for r in page["rows"] if r[1] == 1)
            offset = page["nextOffset"]
        assert total == 278 and len(matches) == 3
    detail = dict(
        question=q["question"],
        columns=meta["columns"],
        source=meta["revision"],
        choice=choice,
        rowsVerified=total,
        matchingRows=matches,
    )
    study.write_once(selection.OUT / "stdio-replay.json", detail)
    print(
        json.dumps(
            dict(interpretations={k: v["value"] for k, v in tally.items()}, rowsVerified=total, matchingRows=matches),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
