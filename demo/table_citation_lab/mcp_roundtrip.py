"""Exercise the public stdio MCP servers and reopen the issued citations in a new process."""

import argparse
import json
import select
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import trial

from demo.table_citation_lab.native import prepare
from fli_demo.file_library_import import build


@contextmanager
def session(module, options):
    with subprocess.Popen(
        [sys.executable, "-m", module, *options], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        rid = 0

        def request(method, params, *, notify=False):
            nonlocal rid
            message = dict(jsonrpc="2.0", method=method, params=params)
            if not notify:
                rid += 1
                message["id"] = rid
            proc.stdin.write(json.dumps(message).encode() + b"\n")
            proc.stdin.flush()
            if not notify:
                if not select.select([proc.stdout], [], [], 15)[0]:
                    proc.kill()
                    raise TimeoutError(f"{module}: {method}")
                response = json.loads(proc.stdout.readline())
                assert response["id"] == rid and "error" not in response, response
                return response["result"]

        try:
            request(
                "initialize",
                dict(
                    protocolVersion="2025-06-18",
                    clientInfo={"name": "offline-roundtrip", "version": "1"},
                    capabilities={},
                ),
            )
            request("notifications/initialized", {}, notify=True)
            tools = {v["name"] for v in request("tools/list", {})["tools"]}
            assert {"search_passages", "bind_answer_citations", "open_row_citation"} <= tools

            def call(name, args, *, error=False):
                assert name in tools
                result = request("tools/call", dict(name=name, arguments=args))
                assert bool(result.get("isError")) == error, result
                return result

            yield call
        finally:
            proc.stdin.close()
            if proc.wait(timeout=10):
                raise RuntimeError(f"{module} exited with {proc.returncode}")


def check(module, args, question, doc, n):
    with session(module, args) as call:
        result = call("search_passages", {"query": question})
        packet = result["structuredContent"]
        alias = packet["rowCitations"][doc][str(n)]
        assert "[" + alias + "]" in result["content"][0]["text"]
        binding = call("bind_answer_citations", {"answer": f"See [{alias}]."})["structuredContent"]
    with session(module, args) as fresh:
        fresh("open_row_citation", {"citation": alias}, error=True)
        saved = fresh("open_row_citation", {"citation": alias, "binding": binding})["structuredContent"]
        canonical = fresh("open_row_citation", {"citation": binding["citations"][alias]})["structuredContent"]
        assert saved == canonical
        assert saved["sources"][-1]["start_line"] == n and saved["sources"][-1]["document"] == doc
    return dict(
        module=module,
        alias=alias,
        revision=saved["sources"][-1]["source_sha256"],
        originalCoordinates=[s["citation"] for s in saved["sources"]],
        nativeFile=saved.get("native", {}).get("file"),
        savedTarget=binding["citations"][alias],
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    noaa = trial.HERE / "fixture/noaa/originals"
    a = check(
        "fli_demo.compact_table_citations_mcp",
        ["--corpus", str(noaa), "--library-id", "transfer-noaa"],
        "Chicago February precipitation and snowfall",
        "chicago-ohare.md",
        6,
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "index"
        originals = prepare.HERE / "originals"
        build(originals, out)
        q = next(q["question"] for q in prepare.read(prepare.HERE / "questions.json") if q["id"] == "m3")
        b = check(
            "fli_demo.native_table_citations_mcp",
            ["--corpus", str(out / "corpus"), "--originals", str(originals), "--library-id", prepare.LIB],
            q,
            "NST-EST2023-CHG.xlsx.md",
            52,
        )
    path = trial.OUT / "stdio-mcp-replay.json"
    if args.verify:
        assert trial.read(path) == [a, b]
    else:
        trial.save(path, [a, b])
    print("Both MCP servers returned source citations and reopened their saved targets in fresh processes.")


if __name__ == "__main__":
    main()
