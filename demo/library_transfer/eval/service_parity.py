"""Replay sealed passage and compact packets over the public MCP stdio service without answering-model calls."""

import argparse
import itertools
import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import study


@contextmanager
def client(corpus, strategy, cache, catalogue=None):
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.service",
            "--corpus",
            str(corpus),
            "--strategy",
            strategy,
            "--cache",
            str(cache),
            *(["--catalogue", str(catalogue)] if catalogue else []),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    ids = itertools.count(1)

    def request(method, params=None, notify=False):
        message = {"jsonrpc": "2.0", "method": method}
        if not notify:
            message["id"] = next(ids)
        if params is not None:
            message["params"] = params
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()
        if not notify:
            response = json.loads(proc.stdout.readline())
            assert response["id"] == message["id"] and "error" not in response
            return response["result"]

    try:
        request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "source-parity", "version": "1"},
            },
        )
        request("notifications/initialized", notify=True)
        expected_tools = {
            "search_library",
            "list_sections",
            "read_section",
            "open_table_citation",
        }
        if strategy == "source_context":
            expected_tools.add("search_table_rows")
        assert {t["name"] for t in request("tools/list")["tools"]} == expected_tools

        def call(tool, arguments):
            return request("tools/call", {"name": tool, "arguments": arguments})

        yield call
    finally:
        proc.stdin.close()
        try:
            status = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        finally:
            proc.stdout.close()
        if status:
            raise RuntimeError(f"MCP server exited with status {status}")


def expected_documents(view):
    return [
        {"document": doc, "revision": revision}
        for doc, revision in dict((s["document"], s["source_sha256"]) for s in view["sources"]).items()
    ]


def searches(panel, corpus, arm, table, cache, field=None, catalogue=None):
    tested = []
    with client(corpus, arm, cache, catalogue) as call:
        for qid, row in table.items():
            wanted = row[field or arm]
            result = call("search_library", {"query": row["question"], "max_tokens": 900})
            assert not result.get("isError"), result.get("content")
            served = result["structuredContent"]
            assert served["evidence"] == wanted["text"] and served["evidenceTokens"] == wanted["tokens"], (panel, qid)
            assert served["documents"] == expected_documents(wanted)
            tested.append(
                dict(panel=panel, id=qid, arm=arm, renderedSHA256=study.qc.digest(served["evidence"].encode()))
            )
    print(panel, arm, len(table), flush=True)
    return tested


def run(cache):
    tested = []
    for panel in ("primary", "external-b-scoped"):
        base, original = study.verify_seal(study.root_for(panel))
        _, raw = study.verify_seal(study.root_for("raw-" + panel))
        corpus = study.ROOT / base["fixture"] / "corpus"
        strategies = {
            "flat": original,
            "nearby": original,
            "structure": original,
            "raw425": raw,
            "raw425_neighbor": raw,
            "raw_multiscale": raw,
        }
        if panel == "primary":
            _, compact = study.verify_seal(study.root_for("compact-primary"))
            strategies["compact"] = compact
        for arm, table in strategies.items():
            tested.extend(searches(panel, corpus, arm, table, cache))
    out = study.RECORDS / "mcp-reader-parity.json"
    study.write_once(
        out,
        {
            "scope": "Real stdio initialize, tool listing and search. Byte-for-byte rendered evidence and token count, "
            "plus exact source document revisions, match the archived pre-service packets. Whole-library and "
            "explicitly named file queries use the same CLI, four MCP tools and 900-token allowance.",
            "searches": len(tested),
            "checks": tested,
        },
    )
    print(out)
    legacy = []
    for stage, arm, field, catalogue in (
        ("unscoped", "adaptive", "adaptive", None),
        ("bundle-dev", "bundle", "bundle900", study.root_for("catalogue-ingest")),
        ("bundle-scoped-b", "bundle", "bundle900", study.root_for("external-b-ingest")),
    ):
        design, rows = study.verify_seal(study.root_for(stage))
        corpus = study.ROOT / design["fixture"] / "corpus"
        legacy.extend(searches(stage, corpus, arm, rows, cache, field, catalogue))
    extra = study.RECORDS / "mcp-adaptive-bundle-parity.json"
    study.write_once(
        extra,
        {
            "scope": "Preexisting adaptive and grouped-source strategies on whole-library and named-file inputs. "
            "Real MCP transport, full rendered evidence, actual evidence-token count and original revisions.",
            "searches": len(legacy),
            "checks": legacy,
        },
    )
    print(extra)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", default=Path(tempfile.gettempdir()) / "library-transfer-mcp-parity.sqlite")
    run(p.parse_args().cache)
