"""Replay one mixed-directory local MCP session using upstream manuals, prose and original Office files."""

import argparse
import hashlib
import itertools
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from demo.library_transfer.reader.engine import tokens

from .html_search import compact


class MixedClient:
    def __init__(self, root, cache, allowed=(), *, full_tools=True):
        self.command = [
            sys.executable,
            "-m",
            "demo.library_transfer.linked_tables.html_mixed",
            "--originals",
            str(root),
            "--cache",
            str(cache),
        ]
        if full_tools:
            self.command.append("--full-tools")
        for f in allowed:
            self.command.extend(["--allow-file", f])
        self.ids = itertools.count(1)
        self.receipts = []
        self.last_display = ""

    def __enter__(self):
        self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        init = self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mixed-replay", "version": "1"},
            },
        )
        self.instructions = init["instructions"]
        self.request("notifications/initialized", notification=True)
        return self

    def request(self, method, params=None, notification=False):
        msg = dict(jsonrpc="2.0", method=method, params=params or {})
        if not notification:
            msg["id"] = next(self.ids)
        sent = compact(msg) + "\n"
        self.proc.stdin.write(sent)
        self.proc.stdin.flush()
        meter = dict(method=method, requestWire=tokens(sent), responseWire=0, sdkText=0)
        self.receipts.append(meter)
        if not notification:
            raw = self.proc.stdout.readline()
            meter["responseWire"] = tokens(raw)
            result = json.loads(raw)
            if result.get("id") != msg["id"] or "error" in result:
                raise ValueError(str(result))
            payload = result["result"]
            self.last_display = "\n".join(c["text"] for c in payload.get("content", []) if c["type"] == "text")
            meter["sdkText"] = tokens(self.last_display)
            return payload

    def call(self, name, **args):
        res = self.request("tools/call", dict(name=name, arguments=args))
        if res["isError"]:
            raise ValueError(res["content"][0]["text"])
        return res["structuredContent"]

    def __exit__(self, *_):
        self.proc.stdin.close()
        self.proc.wait(timeout=30)
        self.proc.stdout.close()
        if self.proc.returncode:
            raise RuntimeError("Local mixed MCP exited unexpectedly")


def source_manifest(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--manual",
        type=Path,
        required=True,
        help="Installed GNU libunistring manual directory containing its original HTML",
    )
    cli.add_argument("--competing-notes", type=Path, required=True, help="Local upstream UTF8Proc NEWS.md")
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    demos = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="mixed-source-replay-") as tmp:
        root = Path(tmp)
        for original in (
            a.manual / "libunistring_21.html",
            a.manual / "libunistring_10.html",
            a.competing_notes,
            demos / "source_context/cell_citation_transfer/originals/seed-intake.xlsx",
            demos / "table_citation_lab/native/originals/breakdown.docx",
            demos / "default_citation_trial/prose_check/source/pg7256.txt",
        ):
            shutil.copyfile(original, root / original.name)
        result = dict(
            sources=source_manifest(root),
            purpose=(
                "Local serving and original-byte integrity demonstration. "
                "The example questions were selected for demonstration."
            ),
            examples={},
        )
        start = perf_counter()
        with MixedClient(root, a.cache) as rpc:
            result["startupSeconds"] = perf_counter() - start
            tool_specs = rpc.request("tools/list")["tools"]
            result["tools"] = [d["name"] for d in tool_specs]
            result["detailedFirstUse"] = dict(
                sdkSchemaAndInstructionTokens=tokens(compact(tool_specs)) + tokens(rpc.instructions),
                wireTokens=sum(m["requestWire"] + m["responseWire"] for m in rpc.receipts),
            )

            def search(name, q):
                views = {}
                for mode in ("passage", "nearby", "guarded"):
                    t = perf_counter()
                    view = rpc.call("search_library", query=q, mode=mode, max_tokens=900)
                    views[mode] = dict(
                        route=view["route"],
                        rpcMs=(perf_counter() - t) * 1000,
                        nativeMs=view["timingMs"],
                        evidenceTokens=view["evidenceTokens"],
                        payloadTokens=view["payloadTokens"],
                        transport=rpc.receipts[-1],
                        firstOriginal=view["hits"][0]["original"]["file"],
                        originalFiles=list(dict.fromkeys(h["original"]["file"] for h in view["hits"])),
                        evidence=view["evidence"],
                        relation=view["relation"],
                    )
                result["examples"][name] = dict(query=q, views=views)
                return view

            h = search(
                "manual",
                "For boundaries between grapheme clusters in the libunistring index, "
                "what is a grapheme cluster an approximation to?",
            )
            rel = h["relation"]
            if not rel:
                raise ValueError("The guarded reader did not activate a manual link on the mixed index")
            opened = rpc.call("follow_link", edge_id=rel["edge_id"], target_id=rel["target_id"])
            for source in (opened["source"], opened["target"]):
                assert result["sources"][source["document"]] == source["revision"]
                raw = (root / source["document"]).read_bytes()[slice(*source["raw_bytes"])]
                assert raw.decode() == source["raw_html"]
            result["examples"]["manual"]["opened"] = dict(
                href=opened["link"]["href"],
                source=opened["source"]["text"],
                target=opened["target"]["text"],
                sourceBytes=opened["source"]["bytes"],
                targetBytes=opened["target"]["bytes"],
                revisions=[opened["source"]["revision"], opened["target"]["revision"]],
            )
            result["examples"]["manual"]["detailedOpenTransport"] = rpc.receipts[-1]
            s = search("worksheet", "What does the seed intake workbook report for Harrier Cress?")
            hit = next(x for x in s["hits"] if x.get("worksheetCell"))
            cell = rpc.call(
                "open_worksheet_cell", document=hit["document"], revision=s["revisions"][hit["document"]], cell="C7"
            )
            assert cell["value"] == {"C7": "1"} and cell["rowLabel"] == {"A7": "Harrier Cress"}
            result["examples"]["worksheet"]["opened"] = cell
            result["examples"]["worksheet"]["detailedOpenTransport"] = rpc.receipts[-1]
            w = search("word", "In the breakdown, what do the breakfast and dinner meal amounts show?")
            wh, offer = next(
                (y, o)
                for y in w["hits"]
                if y["original"]["file"] == "breakdown.docx"
                for o in y["offers"]
                if o["kind"] == "table"
            )
            wd = rpc.call(
                "open_evidence",
                document=wh["document"],
                revision=w["revisions"][wh["document"]],
                handle=offer["handle"],
                anchor_line=offer["anchorLine"],
            )
            assert [v["role"] for v in wd["nativeLocations"]] == ["header", "data"]
            result["examples"]["word"]["opened"] = wd
            result["examples"]["word"]["detailedOpenTransport"] = rpc.receipts[-1]
            p = search("prose", "What did Della decide to sell to buy Jim a Christmas gift?")
            ph, offer = next(
                (y, o)
                for y in p["hits"]
                if y["original"]["file"] == "pg7256.txt"
                for o in y["offers"]
                if o["kind"] == "nearby"
            )
            pr = rpc.call(
                "open_evidence",
                document=ph["document"],
                revision=p["revisions"][ph["document"]],
                handle=offer["handle"],
                anchor_line=offer["anchorLine"],
            )
            assert pr["original"]["revision"] == result["sources"]["pg7256.txt"]
            result["examples"]["prose"]["opened"] = pr
            result["examples"]["prose"]["detailedOpenTransport"] = rpc.receipts[-1]
        with MixedClient(root, a.cache, full_tools=False) as rpc:
            specs = rpc.request("tools/list")["tools"]
            result["compactFirstUse"] = dict(
                sdkSchemaAndInstructionTokens=tokens(compact(specs)) + tokens(rpc.instructions),
                wireTokens=sum(m["requestWire"] + m["responseWire"] for m in rpc.receipts),
                tools=[x["name"] for x in specs],
            )
            for name, r in result["examples"].items():
                for mode, v in r["views"].items():
                    sub = rpc.call("search_library", query=r["query"], mode=mode, max_tokens=900)
                    assert rpc.last_display.split("\n\nOpen\n", 1)[0] == v["evidence"]
                    assert sub["route"] == v["route"] and sub["evidenceTokens"] == v["evidenceTokens"]
                    v["compactTransport"] = rpc.receipts[-1]
                action = {"manual": "linked pair", "worksheet": "worksheet", "word": "table", "prose": "nearby"}[name]
                doc = {
                    "manual": "libunistring_21.html",
                    "worksheet": "seed-intake.xlsx",
                    "word": "breakdown.docx",
                    "prose": "pg7256.txt",
                }[name]
                opts = sub["openings"]
                hit = next(x for x in opts if x["kind"] == action and x["document"] == doc)
                detail = rpc.call("open_result", ref=hit["ref"], **({"cell": "C7"} if name == "worksheet" else {}))
                original = r["opened"]
                if name == "manual":
                    assert [detail[k]["revision"] for k in ("source", "target")] == original["revisions"]
                    assert (
                        detail["source"]["bytes"] == original["sourceBytes"]
                        and detail["target"]["bytes"] == original["targetBytes"]
                    )
                    phrase = "user-perceived character"
                    r["definitionDiagnostic"] = dict(
                        checkedPhrase=phrase,
                        inJoinedTarget=phrase in original["target"],
                        inPacket={m: phrase in p["evidence"] for m, p in r["views"].items()},
                    )
                elif name == "worksheet":
                    assert detail == original
                else:
                    assert (
                        detail["original"] == original["original"]
                        and detail["nativeLocations"] == original["nativeLocations"]
                    )
                r["compactOpen"] = dict(kind=hit["kind"], verifiedSameOriginal=True, transport=rpc.receipts[-1])
        result["code"] = {
            n: hashlib.sha256(Path(__file__).with_name(n).read_bytes()).hexdigest()
            for n in (
                "html_ingest.py",
                "html_search.py",
                "html_service.py",
                "html_mixed.py",
                "html_compact.py",
                "html_mixed_replay.py",
            )
        }
        with a.output.open("x") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
