"""Seed the checked-in GSA preview, perform a real stdio lookup and print its reusable client config."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from fli_demo.native_key_buckets import SmallBucketStore
from fli_demo.native_key_records import NativePlan

REPO = Path(__file__).resolve().parents[2]
PREVIEW = REPO / "demo/source_context/libraries/native-travel"
sys.path.insert(0, str(REPO / "demo/section_discovery/evaluation"))
from mcp_client import LibraryClient  # noqa: E402


class PreviewClient(LibraryClient):
    def __init__(self, config):
        self.proc = subprocess.Popen(
            [config["command"], *config["args"]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self.sequence = 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True, help="An empty or previously seeded local preview store")
    args = parser.parse_args()
    dest = args.store.resolve()
    library = "gsa-preview"
    s = SmallBucketStore.create(dest, library)
    try:
        manifest = json.loads((PREVIEW / "provenance/manifest.json").read_bytes())
        for name in sorted(manifest["originals"]):
            s.publish(name, NativePlan.build(PREVIEW, name, allow_samples=True))
    finally:
        s.close()
    config = {
        "command": sys.executable,
        "args": [
            "-m",
            "fli_demo.native_key_cli",
            "--store",
            str(dest),
            "--library",
            library,
            "--layout",
            "buckets4096",
            "serve",
            "--agent",
            "sample",
        ],
    }
    client = PreviewClient(config)
    try:
        initial = client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "native-key-preview", "version": "1"},
            },
        )
        if initial["protocolVersion"] != "2025-06-18":
            raise RuntimeError("Unexpected protocol version")
        client.send({"method": "notifications/initialized"})
        registered = [t["name"] for t in client.request("tools/list", {})["tools"]]
        if registered != ["lookup_rows"]:
            raise RuntimeError("Unexpected native preview tools")
        packet = client.call("lookup_rows", {"field": "ZIP", "value": "01840", "fiscal_year": 2026})
        if "error" in packet:
            raise RuntimeError(packet["error"])
        answer = packet["boundCells"][0]
        sources = {s["citation"]: s for s in packet["sources"]}
        location = sources[answer["rowCitation"]]["nativeLocation"]
        print(
            json.dumps(
                {
                    "localClientConfig": {"mcpServers": {"gsa-identifiers": config}},
                    "previewAnswer": {
                        "cells": {
                            c["label"]: c["value"]
                            for c in answer["cells"]
                            if c["label"].casefold() in {"name", "zip", "fiscalyear", "oct", "meals"}
                        },
                        "row": answer["rowCitation"],
                        "header": answer["columnsCitation"],
                        "original": location["sourceFile"],
                        "originalSHA256": location["sourceSHA256"],
                        "worksheet": location["sheet"],
                        "nativeRange": location["range"],
                        "sampled": packet["match"]["includesSampledSnapshot"],
                    },
                },
                indent=2,
            )
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
