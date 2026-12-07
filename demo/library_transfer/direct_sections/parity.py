"""Check the actual stdio MCP tool against every frozen scientific-paper opening and reopened source handle."""

import argparse
import gzip
import itertools
import json
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from .service import OPEN, SEARCH


def verify(cache):
    papers = study.RECORDS / "paper-overviews"
    corpus = papers / "corpus"
    questions = study.read(papers / "selection.json")["questions"]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "demo.library_transfer.direct_sections.service",
            "--corpus",
            str(corpus),
            "--cache",
            str(cache),
            "--qasper-paths",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    ids = itertools.count(1)

    def req(method, params, notification=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            msg["id"] = next(ids)
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if notification:
            return None
        response = json.loads(proc.stdout.readline())
        assert response["id"] == msg["id"] and "error" not in response
        return response["result"]

    def call(name, **kwargs):
        result = req("tools/call", {"name": name, "arguments": kwargs})
        assert not result.get("isError"), result.get("content")
        return result["structuredContent"]

    rows = []
    try:
        req(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "source-replay", "version": "1"},
            },
        )
        req("notifications/initialized", {}, True)
        tools = {t["name"] for t in req("tools/list", {})["tools"]}
        assert {SEARCH, OPEN, "search_library", "open_table_citation"} <= tools
        for q in questions:
            archived = json.loads(
                gzip.decompress((papers / "hierarchy/receipts" / (q["id"] + ".json.gz")).read_bytes())
            )
            doc = archived["doc"]
            original = (corpus / doc).read_text().removesuffix("\n")
            revision = study.filehash(corpus / doc)
            for cap in (900, 5500):
                st = perf_counter()
                v = call(SEARCH, document=doc, query=q["question"], max_tokens=cap)
                ms = 1000 * (perf_counter() - st)
                want = archived["views"][f"authorAllLevels/{cap}"]
                assert v["revision"] == revision and tokens(v["evidence"]) == want["tokens"] <= cap
                assert study.qc.digest(v["evidence"].encode()) == want["sha256"]
                first = v["sections"][0]
                cursor = 0
                pieces = []
                reads = 0
                while cursor is not None:
                    reopened = call(
                        OPEN,
                        document=doc,
                        revision=revision,
                        section_id=first["sectionId"],
                        max_tokens=5500,
                        cursor=cursor,
                    )
                    assert reopened["evidenceTokens"] == tokens(reopened["evidence"]) <= 5500
                    pieces.append(reopened["evidence"].split("\n", 1)[1])
                    cursor = reopened["nextCursor"]
                    reads += 1
                a, b = want["trace"][0]["node"]
                assert "".join(pieces) == original[a:b]
                rows.append(
                    dict(
                        question=q["id"],
                        document=doc,
                        budget=cap,
                        evidenceSHA256=want["sha256"],
                        bytes=len(v["evidence"].encode()),
                        evidenceTokens=want["tokens"],
                        modelPayloadTokens=tokens(json.dumps(v, ensure_ascii=False, separators=(",", ":"))),
                        firstNodeReopened=reads,
                        stdioMs=ms,
                    )
                )
    finally:
        proc.stdin.close()
        proc.wait(timeout=60)
        proc.stdout.close()
    assert proc.returncode == 0 and len(rows) == 170
    out = study.RECORDS / "mcp-direct-sections.json"
    if not out.exists():
        study.qc.save(
            out,
            dict(
                completePackets=len(rows),
                wholeFirstSourcesReopened=sum(z["firstNodeReopened"] for z in rows),
                medianStdioMs=median(z["stdioMs"] for z in rows),
                hashes={p.name: study.filehash(p) for p in Path(__file__).parent.glob("*.py")},
                rows=rows,
            ),
        )
    else:
        original = study.read(out)["rows"]
        assert [{k: v for k, v in x.items() if k != "stdioMs"} for x in original] == [
            {k: v for k, v in x.items() if k != "stdioMs"} for x in rows
        ]
    print(len(rows), "exact MCP packet hashes and first section handles verified", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=Path("/private/tmp/library-public-bench/paper-direct-mcp.sqlite"))
    verify(p.parse_args().cache)
