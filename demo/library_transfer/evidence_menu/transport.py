"""Replay selectable options and the model's chosen source bytes over real newline-delimited stdio MCP."""

import argparse
import itertools
import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from demo.library_transfer.eval import study

from .reader import render_menu


@contextmanager
def launch(corpus, catalogue, mode, cache):
    args = [
        sys.executable,
        "-m",
        "demo.library_transfer.evidence_menu.service",
        "--corpus",
        str(corpus),
        "--catalogue",
        str(catalogue),
        "--presentation",
        mode,
        "--cache",
        str(cache),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        ids = itertools.count(1)

        def rpc(method, params, notification=False):
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notification:
                msg["id"] = next(ids)
            process.stdin.write(json.dumps(msg) + "\n")
            process.stdin.flush()
            if not notification:
                result = json.loads(process.stdout.readline())
                assert result["id"] == msg["id"] and "error" not in result
                return result["result"]

        try:
            rpc(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "menu-audit", "version": "1"},
                },
            )
            rpc("notifications/initialized", {}, notification=True)
            assert {t["name"] for t in rpc("tools/list", {})["tools"]} == {"search_options", "open_ranges"}

            def call(name, kwargs):
                result = rpc("tools/call", {"name": name, "arguments": kwargs})
                assert not result["isError"], result
                return result["structuredContent"]

            yield call
        finally:
            process.stdin.close()
            try:
                status = process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
            if status:
                raise RuntimeError(f"Evidence menu service exited with code {status}")


def replay(panel, cache):
    out = study.root_for("menu-" + panel)
    design = study.read(out / "selector-design.json")
    corpus = study.ROOT / design["fixture"] / "corpus"
    sha = study.read(out / "menu-provenance.json")["catalogueSHA256"]
    catalogue = next(p.parent for p in study.RECORDS.glob("*ingest/records.json") if study.filehash(p) == sha)
    menus = {m["id"]: m for m in study.read(out / "menus.json")}
    results = []
    for mode in ("preview", "description"):
        with launch(corpus, catalogue, mode, cache) as call:
            for r in study.read(out / "selections.json"):
                if r["mode"] != mode:
                    continue
                q = r["id"]
                options = call("search_options", {"query": menus[q]["question"]})
                assert options["options"] == render_menu(menus[q], mode)
                v = call("open_ranges", {"menu": options["menu"], "choices": r["choices"]})
                source = r["view"]
                assert (v["selected"], v["rejected"], v["evidence"], v["evidenceTokens"]) == (
                    source["selected"],
                    source["rejected"],
                    source["text"],
                    source["tokens"],
                )
                assert v["revisions"] == {s["document"]: s["source_sha256"] for s in source["sources"]}
                results.append(
                    {
                        "id": q,
                        "presentation": mode,
                        "options": study.qc.digest(options["options"].encode()),
                        "verifiedOriginals": study.qc.digest(v["evidence"].encode()),
                    }
                )
    data = {"stage": panel, "toolsCalls": 2 * len(results), "checks": results}
    study.write_once(out / "menu-stdio-parity.json", data)
    print(panel, data["toolsCalls"], "real MCP search/open calls replayed", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("primary", "unscoped"))
    p.add_argument("--cache", type=Path, required=True)
    a = p.parse_args()
    replay(a.panel, a.cache)
