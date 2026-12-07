"""Exercise the installed local dense model and the same stdio protocol a user connects to."""

import itertools
import json
import subprocess
import sys

from demo.library_transfer.linked_tables.html_search import compact
from demo.library_transfer.reader.engine import tokens


def test_stdio_rank_link_reopen_page_and_reject_changed_file(tmp_path):
    inputs = tmp_path / "originals"
    inputs.mkdir()
    source = inputs / "shipping.html"
    target = inputs / "directory.html"
    source.write_text("""<title>Ferry routes</title><p>Tickets are sold by the harbour association.</p>
    <table><caption>Scheduled dockings</caption><tr><th>Vessel</th><th>Dock</th></tr>
    <tr><td>Calypso</td><td><a href="directory.html#copper">Copper Quay</a></td></tr></table>""")
    target.write_text("""<title>Directory</title><h2 id="copper">Copper Quay</h2>
    <p>The quay superintendent is Elena Sandoval, on weekdays.</p><h2 id="other">Oak Wharf</h2>
    <p>Oak Wharf is overseen by Marco.</p>""")
    (inputs / "novel.html").write_text(
        "<title>A short novel</title><p>Mira inspects the vellum page during the first snow.</p>"
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.linked_tables.html_service",
            "--originals",
            str(inputs),
            "--cache",
            str(tmp_path / "vectors.sqlite"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    ids = itertools.count(1)

    def request(method, params=None, notification=False):
        msg = dict(jsonrpc="2.0", method=method, params=params or {})
        if not notification:
            msg["id"] = next(ids)
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if not notification:
            resp = json.loads(proc.stdout.readline())
            assert resp["id"] == msg["id"]
            return resp["result"]

    def call(name, **args):
        return request("tools/call", dict(name=name, arguments=args))

    def ok(name, **args):
        got = call(name, **args)
        assert not got["isError"], got
        return got["structuredContent"]

    try:
        request(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
        )
        request("notifications/initialized", notification=True)
        assert {t["name"] for t in request("tools/list")["tools"]} == {"search_html", "open_source", "follow_link"}
        question = "Who is the quay superintendent for the dock the vessel Calypso uses?"
        result = ok("search_html", query=question)
        assert result["route"] == "linked" and len(result["links"]) == 1
        assert tokens(compact(result)) == result["tokens"] <= 900
        link = result["links"][0]
        row = ok("open_source", unit_id=link["source"])
        assert row["kind"] == "row" and "Calypso" in row["raw_html"]
        assert row["outgoing"][0]["id"] == link["id"]
        assert source.read_bytes()[slice(*row["raw_bytes"])].decode() == row["raw_html"]
        candidates = ok("follow_link", edge_id=link["id"])
        assert len(candidates["targets"]) == 2 and not candidates["next_offset"]
        selected = next(t for t in candidates["targets"] if "Elena" in t["preview"])
        joined = ok("follow_link", edge_id=link["id"], target_id=selected["id"])
        assert joined["target"]["raw_html"] == "<p>The quay superintendent is Elena Sandoval, on weekdays.</p>"
        assert joined["cell"]["text"] == "Copper Quay"
        assert [x["text"] for x in joined["headers"]] == ["Vessel", "Dock"]
        assert joined["caption"]["text"] == "Scheduled dockings"
        assert "directory.html#copper" in joined["anchor"]["html"]
        assert ok("search_html", query="Mira examines a vellum manuscript", document="novel.html")["route"] == "passage"
        for mode in ("passage", "nearby", "parts"):
            res = ok("search_html", query=question, mode=mode, max_tokens=325)
            assert res["evidence"] and not res["links"] and tokens(compact(res)) == res["tokens"] <= 325
            for e in res["evidence"]:
                exact = ok("open_source", unit_id=e["id"])
                assert exact["text"][slice(*e["slice"])] == e["text"]
        assert call("follow_link", edge_id=link["id"], target_id=row["id"])["isError"]
        target.write_text("<p>A new revision was installed.</p>")
        assert call("follow_link", edge_id=link["id"], target_id=selected["id"])["isError"]
        assert call("follow_link", edge_id=link["id"])["isError"]
        assert call("search_html", query=question)["isError"]
        source.write_text("<p>Changed source.</p>")
        assert call("open_source", unit_id=row["id"])["isError"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)
        proc.stdout.close()
        assert proc.returncode == 0


def test_empty_library(tmp_path):
    import pytest

    from demo.library_transfer.linked_tables.html_ingest import HTMLLibrary
    from demo.library_transfer.linked_tables.html_search import HTMLSearch

    with pytest.raises(ValueError, match="no searchable text"):
        HTMLSearch(HTMLLibrary(tmp_path), None)
