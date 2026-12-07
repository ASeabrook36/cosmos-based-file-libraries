import itertools
import json
import subprocess
import sys


def test_mixed_hits_and_openings_through_stdio(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    report = corpus / "report.md"
    report.write_text(
        "# Annual report\n## Operations\nMargins fell after shipping increased.\n"
        "## Cash\n| Currency | 2026 |\n| --- | --- |\n| Sterling | 61 |\n| Franc | 79 |"
    )
    (corpus / "story.txt").write_text("Mira had waited months for the ferry.\nShe arrived at sunrise.")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.capabilities.service",
            "--corpus",
            str(corpus),
            "--cache",
            str(tmp_path / "vectors.sqlite"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    counter = itertools.count(1)

    def request(method, params=None, notification=False):
        payload = dict(jsonrpc="2.0", method=method, params=params or {})
        if not notification:
            payload["id"] = next(counter)
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        if not notification:
            result = json.loads(proc.stdout.readline())
            assert result["id"] == payload["id"] and "error" not in result
            return result["result"]

    def call(name, **kwargs):
        return request("tools/call", dict(name=name, arguments=kwargs))

    try:
        request(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
        )
        request("notifications/initialized", notification=True)
        assert {x["name"] for x in request("tools/list")["tools"]} == {"search_library", "open_evidence"}
        story = call("search_library", document="story.txt", query="when did Mira arrive?")["structuredContent"]
        assert all(o["kind"] == "nearby" for h in story["hits"] for o in h["offers"])
        response = call("search_library", document=report.name, query="What was the sterling figure?", max_tokens=500)
        hit = response["structuredContent"]
        choice = next(o for h in hit["hits"] for o in h["offers"] if o["kind"] == "table" and o["anchorLine"] == 7)
        params = dict(
            document=report.name,
            revision=hit["revisions"][report.name],
            handle=choice["handle"],
            anchor_line=choice["anchorLine"],
            max_tokens=160,
        )
        opened = call("open_evidence", **params)["structuredContent"]
        assert (
            opened["ranges"] == [[5, 5], [7, 7]] and "2026" in opened["evidence"] and "Sterling" in opened["evidence"]
        )
        report.write_text("Updated")
        assert call("open_evidence", **params)["isError"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)
        proc.stdout.close()
        assert proc.returncode == 0
