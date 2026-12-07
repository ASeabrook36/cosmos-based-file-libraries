"""Serve exact rows from the verified, immutable six-workbook SQLite export over local MCP."""

import argparse
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = "read_worksheet_cells"
PROTOCOL = "2025-06-18"
MAX_FRAME = 65536

if sys.version_info < (3, 10):  # noqa: UP036 -- the ZIP also runs outside the repository environment.
    sys.exit("Use Python 3.10 or newer to run the portable worksheet reader.")

# Resolve this known sibling even under isolated Python, with no dependency on cwd or site-packages.
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("worksheet_export_verifier", HERE / "verify_store.py")
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


def definition(books):
    return {
        "name": TOOL,
        "description": "Read one exact Census row. Choose a listed workbook. Omit columns for all data columns.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workbook": {"type": "string", "enum": sorted(books)},
                "row": {"type": "string", "minLength": 1, "maxLength": 160},
                "columns": {
                    "type": "array",
                    "items": {"type": "string", "pattern": "^[A-Z]{1,3}$"},
                    "minItems": 1,
                    "maxItems": 32,
                    "uniqueItems": True,
                },
            },
            "required": ["workbook", "row"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    }


class Reader:
    def __init__(self, folder):
        database, sql = folder / "worksheet-cells.sqlite", folder / "south-dakota.sql"
        expected = json.loads((folder / "receipt.json").read_bytes())["verifiedExport"]
        if verifier.stamp(database) != expected["database"] or verifier.stamp(sql) != expected["sql"]:
            raise ValueError("Export checksum differs from its packaged receipt")
        if verifier.verify(database, sql) != expected:
            raise ValueError("Export contents differ from its packaged receipt")
        self.books = expected["workbooks"]
        self.db = sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)
        self.db.execute("PRAGMA query_only=ON")

    def item(self, pk, key):
        hit = self.db.execute("SELECT body FROM item WHERE pk=? AND id=?", (pk, key)).fetchone()
        return json.loads(hit[0]) if hit else None

    def read(self, args):
        if not isinstance(args, dict) or set(args) - {"workbook", "row", "columns"}:
            raise ValueError("Use workbook, row and optional columns")
        book, row = args.get("workbook"), args.get("row")
        if not isinstance(book, str) or book not in self.books:
            raise ValueError("Choose exactly one original workbook filename from the advertised enum")
        if not isinstance(row, str) or not 1 <= len(row) <= 160 or not (key := verifier.normalized(row)):
            raise ValueError("Supply a geographic row label, up to 160 characters")
        scope = self.books[book]
        pk, rev = scope["partition"], scope["revision"]
        active = self.item(pk, "active")
        if active["revision"] != rev:
            raise ValueError("Workbook generation differs from the verified export")
        src = active["source"]
        header = self.item(pk, scope["headerId"])
        fields = list(header["columns"])
        label = header["keyColumn"]
        cols = args.get("columns", [c for c in fields if c != label])
        if (
            not isinstance(cols, list)
            or not 1 <= len(cols) <= 32
            or any(not isinstance(c, str) or c not in fields for c in cols)
            or len(set(cols)) != len(cols)
        ):
            raise ValueError("Specify unique uppercase physical column letters present in this workbook")
        group = self.item(pk, "rows:" + rev + ":" + verifier.sha(verifier.packed(key)))
        out = {"source": src, "revision": rev, "context": [], "matchingRows": 0, "cells": []}
        if group is None:
            return out
        if len(group["rows"]) != 1:
            raise ValueError("The normalized row label is ambiguous in this workbook")
        n, values = group["rows"][0]
        name = values[fields.index(label)]
        citation = f"{src['snapshot']}:L{n}"
        out.update(
            context=header["context"],
            matchingRows=1,
            rowLabel={"address": f"{label}{n}", "value": name},
            citation=citation,
        )
        for col in cols:
            refs = header["columns"][col]
            out["cells"].append(
                {
                    "workbook": src["snapshot"],
                    "cell": f"{col}{n}",
                    "row": name,
                    "headers": [header["labels"][ref] for ref in refs],
                    "headerCells": refs,
                    "value": values[fields.index(col)],
                    "citation": citation,
                }
            )
        return out


def error(iden, code, message):
    return {"jsonrpc": "2.0", "id": iden, "error": {"code": code, "message": message}}


class Session:
    def __init__(self, reader):
        self.reader = reader
        self.state = "new"

    def handle(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return error(None, -32600, "Invalid request")
        method, params = msg["method"], msg.get("params", {})
        if "id" not in msg:
            if method == "notifications/initialized" and self.state == "negotiated":
                self.state = "ready"
            return None
        i = msg["id"]
        if type(i) not in (int, str):
            return error(None, -32600, "Invalid request id")
        if not isinstance(params, dict):
            return error(i, -32602, "Expected object params")
        if method == "initialize":
            if self.state != "new":
                return error(i, -32600, "Already initialized")
            if (
                not isinstance(params.get("protocolVersion"), str)
                or not isinstance(params.get("capabilities"), dict)
                or not isinstance(params.get("clientInfo"), dict)
                or not all(isinstance(params["clientInfo"].get(k), str) for k in ("name", "version"))
            ):
                return error(i, -32602, "Expected protocolVersion, capabilities, clientInfo")
            self.state = "negotiated"
            result = {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "portable-worksheet-cells", "version": "1.0"},
            }
        elif method == "ping":
            result = {}
        elif self.state != "ready":
            return error(i, -32002, "Initialize and send notifications/initialized first")
        elif method == "tools/list":
            result = {"tools": [definition(self.reader.books)]}
        elif method == "tools/call":
            if params.get("name") != TOOL:
                return error(i, -32602, "Unknown tool")
            try:
                payload = self.reader.read(params.get("arguments"))
            except ValueError as exc:
                result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
            else:
                result = {
                    "structuredContent": payload,
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                }
        else:
            return error(i, -32601, "Unknown method")
        return {"jsonrpc": "2.0", "id": i, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--client-config", action="store_true", help="Print stdio client configuration for this location"
    )
    args = parser.parse_args()
    if args.client_config:
        config = {"command": sys.executable, "args": ["-I", "-S", str(Path(__file__).resolve())]}
        print(json.dumps({"mcpServers": {"worksheet-cells": config}}, indent=2))
        return
    try:
        reader = Reader(HERE)
    except (OSError, KeyError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Cannot open verified worksheet export: {exc}\n")
    try:
        session = Session(reader)
        while line := sys.stdin.buffer.readline(MAX_FRAME + 1):
            if len(line) > MAX_FRAME:
                while line and not line.endswith(b"\n"):
                    line = sys.stdin.buffer.readline(MAX_FRAME + 1)
                print(json.dumps(error(None, -32600, "Request exceeds the 64 KiB frame limit")), flush=True)
                continue
            try:
                result = session.handle(json.loads(line))
            except (ValueError, RecursionError):
                result = error(None, -32700, "Invalid JSON")
            if result is not None:
                print(json.dumps(result), flush=True)
    finally:
        reader.db.close()


if __name__ == "__main__":
    main()
