"""Serve the current reader or the reader with scoped reference following over local MCP stdio."""

from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path

from demo.reference_follow.reader import ARMS, Library, tools_for
from fli_demo.section_mcp import Server, serve


class ReferenceServer(Server):
    def __init__(self, library, arm="follow"):
        self.library = library
        self.session = library.session(arm)
        self.initialized = False
        self.ready = False
        self.tools = {schema["name"]: schema for schema in tools_for(arm)}

    def tool_list(self):
        return [{**s, "annotations": {"readOnlyHint": True, "openWorldHint": False}} for s in self.tools.values()]

    def call(self, name, args):
        return self.session.call(name, args)

    def handle(self, message):
        response = super().handle(message)
        if response and "structuredContent" in response.get("result", {}):
            # Match the timed reader's model-visible text; retain source revisions and spans for the MCP client.
            result = response["result"]
            packet = result.pop("structuredContent")
            result["content"] = [{"type": "text", "text": packet["view"]}]
            result["_meta"] = {"hits": packet["hits"], "evidence": packet["evidence"]}
        elif response and response.get("result", {}).get("isError"):
            result = response["result"]
            result["content"][0]["text"] = "Request error: " + result["content"][0]["text"]
            result["_meta"] = {"hits": [], "evidence": []}
        return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--arm", choices=ARMS, default="follow")
    args = parser.parse_args()
    with closing(Library(args.corpus)) as lib:
        serve(ReferenceServer(lib, args.arm))


if __name__ == "__main__":
    main()
