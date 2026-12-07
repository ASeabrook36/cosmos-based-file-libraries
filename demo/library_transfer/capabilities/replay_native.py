"""Replay a worksheet, Word table and prose through the actual mixed-source MCP with local search only."""

import itertools
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from demo.library_transfer.eval import study


def run():
    root = study.ROOT
    files = [
        root / "demo/source_context/cell_citation_transfer/originals/seed-intake.xlsx",
        root / "demo/table_citation_lab/native/originals/breakdown.docx",
    ]
    story = next(x for x in sorted((study.RECORDS / "capability-library-files/corpus").glob("fiction-*.md")))
    with tempfile.TemporaryDirectory(prefix="native-capability-replay-") as tmp:
        source = Path(tmp) / "originals"
        source.mkdir()
        for file in [*files, story]:
            shutil.copyfile(file, source / file.name)
        proc = subprocess.Popen(
            [sys.executable, "-m", "demo.library_transfer.capabilities.native_service", "--originals", str(source)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        seq = itertools.count(1)

        def rpc(method, params, notification=False):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if not notification:
                msg["id"] = next(seq)
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            if not notification:
                resp = json.loads(proc.stdout.readline())
                assert "error" not in resp and resp["id"] == msg["id"]
                return resp["result"]

        def call(name, **kwargs):
            v = rpc("tools/call", dict(name=name, arguments=kwargs))
            assert not v.get("isError"), v["content"]
            return v["structuredContent"]

        try:
            rpc(
                "initialize",
                dict(protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="native-check", version="1")),
            )
            rpc("notifications/initialized", {}, True)
            tool_names = [t["name"] for t in rpc("tools/list", {})["tools"]]
            assert "open_worksheet_cell" in tool_names
            q = call("search_library", query="Harrier Cress packets", document=files[0].name + ".md", max_tokens=1200)
            seen = next(h for h in q["hits"] if 7 in h.get("worksheetCell", {}).get("rows", []))
            z = call(
                "open_worksheet_cell", document=seen["document"], revision=q["revisions"][seen["document"]], cell="C7"
            )
            assert z["rowLabel"] == {"A7": "Harrier Cress"} and z["value"] == {"C7": "1"}
            assert [next(iter(h)) for h in z["headers"]] == ["B4:G4", "B5:C5", "C6"]
            w = call(
                "search_library", query="deduct breakfast lunch dinner", document=files[1].name + ".md", max_tokens=900
            )
            wh, wo = next((h, o) for h in w["hits"] for o in h["offers"] if o["kind"] == "table")
            opened = call(
                "open_evidence",
                document=wh["document"],
                revision=w["revisions"][wh["document"]],
                handle=wo["handle"],
                anchor_line=wo["anchorLine"],
            )
            assert [r["role"] for r in opened["nativeLocations"]] == ["header", "data"]
            title = story.read_text().splitlines()[0]
            p = call("search_library", query=title.lstrip("# "), document=story.name + ".md", max_tokens=250)
            kinds = sorted({o["kind"] for h in p["hits"] for o in h["offers"]})
            assert kinds == ["nearby"] and all("worksheetCell" not in h for h in p["hits"])
            summary = dict(
                originals={f.name: study.filehash(f) for f in [*files, story]},
                tools=tool_names,
                workbook=z,
                wordTable=dict(
                    original=opened["original"],
                    originalLocations=opened["nativeLocations"],
                    evidence=opened["evidence"],
                ),
                prose=dict(document=story.name, readerChoices=kinds, hits=len(p["hits"])),
                interpretation="Transport, source and address replay only. This does not score an agent answer.",
            )
            study.write_once(study.RECORDS / "capability-native-replay.json", summary)
            print(z, kinds, flush=True)
        finally:
            proc.stdin.close()
            proc.wait(timeout=45)
            proc.stdout.close()
            assert proc.returncode == 0


if __name__ == "__main__":
    run()
