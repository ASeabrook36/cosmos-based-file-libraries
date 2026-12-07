import json
import subprocess
import sys


def test_mcp_search_outline_open_and_reject_changed_source(tmp_path):
    source = tmp_path / "manual.md"
    source.write_text(
        "# Service Manual\n## Inspection\nThe green meter must be inspected each Friday.\n"
        "## Schedule\n| Meter | Due date |\n| --- | --- |\n| Amber | 9 July |\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "demo.library_transfer.service", "--corpus", str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )

    def send(request):
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", **request}) + "\n")
        proc.stdin.flush()
        if "id" in request:
            return json.loads(proc.stdout.readline())["result"]

    def call(name, args):
        return send({"id": 3, "method": "tools/call", "params": {"name": name, "arguments": args}})

    try:
        send(
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            }
        )
        send({"method": "notifications/initialized"})
        desc = send({"id": 2, "method": "tools/list", "params": {}})
        assert {t["name"] for t in desc["tools"]} == {
            "search_library",
            "list_sections",
            "read_section",
            "open_table_citation",
        }
        selected = call("search_library", {"query": "When is the green meter inspected?", "max_tokens": 150})[
            "structuredContent"
        ]
        assert "Friday" in selected["evidence"] and selected["evidenceTokens"] <= 150
        doc = selected["documents"][0]
        outline = call("list_sections", doc)["structuredContent"]["sections"]
        section = next(o for o in outline if "Inspection" in o["path"])
        args = {**doc, "section": section["section"], "max_tokens": 150}
        assert "Friday" in call("read_section", args)["structuredContent"]["evidence"]
        schedule = next(o for o in outline if "Schedule" in o["path"])
        table = call("read_section", {**doc, "section": schedule["section"]})["structuredContent"]
        handles = table["tableCitations"]
        assert len(handles) == 1
        citation = {"citation": handles[0]["citation"]}
        evidence = call("open_table_citation", citation)["structuredContent"]["evidence"]
        assert "| Meter | Due date |" in evidence and "| Amber | 9 July |" in evidence
        source.write_text("Changed revision")
        assert call("open_table_citation", citation)["isError"]
        assert call("read_section", args)["isError"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=15)
        proc.stdout.close()
