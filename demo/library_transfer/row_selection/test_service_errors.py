"""The MCP surface must not label an unavailable source-proof page as a successful reopening."""

import pytest

from demo.library_transfer.mixed_operations.reader import OUT, sources
from demo.library_transfer.row_selection import service


def test_invalid_proof_page_fails_at_the_mcp_boundary():
    if not (OUT / "B" / "table" / "sources.json").is_file():
        pytest.skip("original mixed development library is unavailable")
    docs = sources("B")
    d = next(x for x in docs if x["id"] == "spider-36901335ae6a")
    if not (service.prepare.CACHE / "spider-sql-transfer" / d["table"]["origin"]["member"]).is_file():
        pytest.skip("the original public SQLite fixture is unavailable")
    s = service.LibraryServer("B", docs, None, None)
    s.handle(
        {
            "jsonrpc": "2.0",
            "id": 0,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        }
    )
    s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(name, arguments):
        return s.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
        )["result"]

    selected = call("select_rows", {"source": d["id"], "revision": d["revision"], "plan": {"select": [0], "limit": 1}})
    assert not selected["isError"]
    receipt = selected["structuredContent"]["citation"]
    reopened = call("open_selection", {"receipt": receipt, "offset": -1})
    assert reopened.get("isError") or reopened.get("structuredContent", {}).get("status") == "unavailable"
