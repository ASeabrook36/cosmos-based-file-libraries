"""Read-only MCP stdio server for the local section discovery study (2025-06-18)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .section_discovery import ARMS, QUERY_CHARS, Library, inventory, load_sections

PROTOCOL = "2025-06-18"
DEFAULT_CORPUS = Path("demo/section_discovery/corpus")
DEFAULT_DESCRIPTIONS = Path("demo/section_discovery/descriptions.json")

QUERY = {"type": "string", "minLength": 1, "maxLength": QUERY_CHARS}
TOOLS = {
    "search_passages": (
        "Search all documents for original source passages. Use the returned citation for supported facts. "
        "Use the reference to read the surrounding authored section.",
        {"query": QUERY},
        ["query"],
    ),
    "find_sections": (
        "Find candidate sections across documents by subject. Inspect the heading path and open promising references "
        "with read_source. Discovery hints are not source evidence.",
        {"query": QUERY},
        ["query"],
    ),
    "read_source": (
        "Read original lines owned directly by a section. Copy a reference from either search tool. "
        "Use next_start_line to continue a long section or pass a source line for a targeted read. "
        "Cite only the lines actually delivered.",
        {"reference": {"type": "string"}, "start_line": {"type": "integer", "minimum": 1}},
        ["reference"],
    ),
}


def encoded(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Server:
    def __init__(self, library: Library):
        self.library = library
        self.initialized = False
        self.ready = False
        self.tools = {
            name: spec for name, spec in TOOLS.items() if name != "find_sections" or library.arm != "passages"
        }

    def tool_list(self) -> list[dict]:
        return [
            {
                "name": name,
                "description": desc,
                "inputSchema": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                    "additionalProperties": False,
                },
                "annotations": {"readOnlyHint": True, "openWorldHint": False},
            }
            for name, (desc, props, required) in self.tools.items()
        ]

    def call(self, name: str, args: dict) -> dict:
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError(f"invalid arguments for {name}")
        if name == "read_source":
            if "start_line" in args and type(args["start_line"]) is not int:
                raise ValueError("start_line must be an integer")
            return self.library.read(**args)
        return self.library.search(args["query"], sections=name == "find_sections")

    def handle(self, message) -> dict | None:
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            return rpc_error(None, -32600, "Invalid request")
        method = message["method"]
        if "id" not in message:
            if method == "notifications/initialized" and self.initialized:
                self.ready = True
            return None
        rid = message["id"]
        if type(rid) not in (str, int):
            return rpc_error(None, -32600, "Invalid request id")
        params = message.get("params", {})
        if not isinstance(params, dict):
            return rpc_error(rid, -32602, "Expected named parameters")
        if method == "initialize":
            if (
                self.initialized
                or not isinstance(params.get("protocolVersion"), str)
                or not isinstance(params.get("clientInfo"), dict)
                or not isinstance(params.get("capabilities"), dict)
            ):
                return rpc_error(rid, -32602, "Invalid initialization")
            self.initialized = True
            result = {
                "protocolVersion": PROTOCOL,
                "serverInfo": {"name": "fli-local-library", "version": "1.0.0"},
                "capabilities": {"tools": {}},
                "instructions": "Search the local library and cite original source line ranges for claims.",
            }
        elif method == "ping":
            result = {}
        elif not self.ready:
            return rpc_error(rid, -32600, "Initialize the MCP session before using tools")
        elif method == "tools/list":
            result = {"tools": self.tool_list()}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in self.tools:
                return rpc_error(rid, -32602, "Unknown tool")
            try:
                data = self.call(name, params.get("arguments", {}))
                result = {
                    "content": [{"type": "text", "text": encoded(data)}],
                    "structuredContent": data,
                    "isError": False,
                }
            except ValueError as error:
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        else:
            return rpc_error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def rpc_error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def serve(server: Server) -> None:
    for line in sys.stdin.buffer:
        try:
            message = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            reply = rpc_error(None, -32700, "Invalid JSON")
        else:
            reply = server.handle(message)
        if reply is not None:
            print(encoded(reply), flush=True)


def interactive(server: Server) -> None:
    refs = []
    print("p WORDS searches passages; s WORDS finds sections; r NUMBER [LINE] reads a result; q quits.")
    while True:
        try:
            raw = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        cmd, _, argument = raw.partition(" ")
        try:
            if cmd == "q":
                return
            if cmd in {"p", "s"}:
                tool = "search_passages" if cmd == "p" else "find_sections"
                if tool not in server.tools:
                    raise ValueError("section discovery is unavailable in this condition")
                result = server.call(tool, {"query": argument})
                rows = result.get("sources", result.get("sections", []))
                refs = [item["reference"] for item in rows]
                if not rows:
                    print("No matches.")
                for i, row in enumerate(rows, 1):
                    print(f"[{i}] {' / '.join(row['heading_path'])} (lines {row['start_line']}-{row['end_line']})")
                    print(row.get("text", row.get("description", "")))
            elif cmd == "r":
                numbers = argument.split()
                if not 1 <= len(numbers) <= 2 or not 1 <= int(numbers[0]) <= len(refs):
                    raise ValueError("choose a displayed result number and optionally a starting line")
                args = {"reference": refs[int(numbers[0]) - 1]}
                if len(numbers) == 2:
                    args["start_line"] = int(numbers[1])
                result = server.call("read_source", args)
                row = result["sources"][0]
                print(row["citation"], row["text"], sep="\n")
                if result["next_start_line"] is not None:
                    print(f"Continue with r {numbers[0]} {result['next_start_line']}")
            else:
                print("Use p, s, r or q.")
        except ValueError as error:
            print(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS, help="directory of UTF-8 Markdown sources")
    parser.add_argument("--arm", choices=ARMS, default="headings")
    parser.add_argument("--descriptions", type=Path, default=DEFAULT_DESCRIPTIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--inventory", action="store_true", help="print section IDs and original source for summary creation"
    )
    mode.add_argument("--interactive", action="store_true", help="open the terminal demo instead of the MCP transport")
    options = parser.parse_args()
    try:
        if options.inventory:
            print(encoded(inventory(load_sections(options.corpus))))
            return
        server = Server(Library(options.corpus, options.arm, options.descriptions))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Cannot open local library: {error}\n")
    if options.interactive:
        interactive(server)
    else:
        serve(server)


if __name__ == "__main__":
    main()
