"""Retain and count rejected empty resource discovery turns, then request a new source-only answer or grade."""

import argparse
import json
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import native, ocr_control


def inspect(folder):
    events = []
    tools = []
    usage = Counter()
    for p in sorted(folder.glob("events-*.jsonl")):
        events.append(study.filehash(p))
        for line in p.read_text().splitlines():
            if not line.startswith("{"):
                continue
            event = json.loads(line)
            item = event.get("item", {})
            if event.get("type") == "turn.completed":
                usage.update(event["usage"])
            if item.get("type") == "mcp_tool_call" and event.get("type") == "item.completed":
                tool = item.get("tool")
                result = item.get("result") or {}
                blocks = result.get("content", [])
                expected = {
                    "list_mcp_resources": {"resources": []},
                    "list_mcp_resource_templates": {"resourceTemplates": []},
                }
                if (
                    item.get("server") != "codex"
                    or tool not in expected
                    or len(blocks) != 1
                    or blocks[0].get("type") != "text"
                    or json.loads(blocks[0]["text"]) != expected[tool]
                ):
                    raise ValueError("Unexpected tool or substantive result in source-only trial")
                tools.append(tool)
    return dict(tools=tools, usage=dict(usage), eventHashes=events)


@contextmanager
def source_only(out):
    session = study.native.session

    def strict(label, prompt, schema, model, live):
        private = study.native.WORK / "sessions" / label
        # A different receipt generator may reuse a previously accepted source-only turn.
        for _ in range(5):
            if (
                live
                and private.exists()
                and not (private / "receipt.json").exists()
                and not (out / "sessions" / label / "receipt.json").exists()
            ):
                rejected = inspect(private)
                if rejected["tools"]:
                    retained = (
                        study.native.WORK
                        / "protocol-exclusions"
                        / label
                        / study.qc.digest("".join(rejected["eventHashes"]).encode())[:16]
                    )
                    retained.parent.mkdir(parents=True, exist_ok=True)
                    private.rename(retained)
                    study.write_once(
                        out / "protocol-exclusions" / label / (retained.name + ".json"),
                        dict(
                            **rejected,
                            inputSHA256=study.qc.digest(prompt.encode()),
                            model=model,
                            retainedPath=str(retained),
                        ),
                    )
            try:
                return session(label, prompt, schema, model, live)
            except RuntimeError as err:
                if not live or "Unexpected model event mcp_tool_call" not in str(err):
                    raise
        raise RuntimeError("Five consecutive source-only attempts invoked unrequested tools")

    with patch.object(study.native, "session", strict):
        yield


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    cli.add_argument("--ocr", action="store_true")
    cli.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    cli.add_argument("--verify", action="store_true")
    a = cli.parse_args()
    out = study.root_for(("published-pdf-ocr-" if a.ocr else "published-pdf-") + a.panel.lower())
    study.write_once(
        out / "strict-source-protocol.json",
        dict(
            implementation=study.filehash(Path(__file__)),
            handling=(
                "Reject and retain any answer with resource discovery, even if both lists are empty. "
                "Record its full provider usage and request a fresh response with the same original inputs."
            ),
        ),
    )
    with source_only(out):
        (ocr_control.run if a.ocr else native.run)(a.panel, a.workers, not a.verify)
