"""Operate a local durable Markdown evidence projection with JSON-in / JSON-out commands."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from fli.errors import ApiError

from .context_projection import Projection
from .section_mcp import encoded


def read_json(path):
    return json.load(sys.stdin) if path == "-" else json.loads(Path(path).read_bytes())


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--store", type=Path, required=True, help="Directory of isolated SQLite library projections")
    cli.add_argument("--library", required=True)
    commands = cli.add_subparsers(dest="command", required=True)
    init = commands.add_parser("create")
    init.add_argument("--kind", choices=("shared", "personal"), default="shared")
    init.add_argument("--bound-agent")
    ingest = commands.add_parser("put")
    ingest.add_argument("document_id")
    ingest.add_argument("file", type=Path)
    ingest.add_argument("--expected-generation", type=int)
    sync = commands.add_parser("sync", help="Create or replace each top-level Markdown file, using its name as its ID")
    sync.add_argument("folder", type=Path)
    remove = commands.add_parser("retire")
    remove.add_argument("document_id")
    remove.add_argument("--expected-generation", type=int)
    for action in ("search", "read", "attach", "bind", "manifest"):
        op = commands.add_parser(action)
        op.add_argument("--agent", required=True)
        if action in {"search", "attach"}:
            op.add_argument("query")
        if action in {"read", "attach", "bind"}:
            op.add_argument("input", help="JSON file or - for stdin")
        if action == "search":
            op.add_argument("--passages-only", action="store_true")
        if action == "manifest":
            op.add_argument("document_id")
    return cli


def run(store, cmd):
    if cmd.command == "create":
        return {"libraryId": store.library_id, "kind": cmd.kind, "boundAgentId": cmd.bound_agent}
    if cmd.command == "put":
        return store.publish(
            cmd.document_id, cmd.file.name, cmd.file.read_bytes(), expected_generation=cmd.expected_generation
        )
    if cmd.command == "sync":
        files = sorted(f for f in cmd.folder.iterdir() if f.is_file() and f.suffix.casefold() == ".md")
        if not files:
            raise ValueError("Expected at least one top-level Markdown file")
        return [store.publish(f.name, f.name, f.read_bytes()) for f in files]
    if cmd.command == "retire":
        return {
            "documentId": cmd.document_id,
            "retired": store.retire(cmd.document_id, expected_generation=cmd.expected_generation),
        }
    if cmd.command == "manifest":
        return store.manifest(cmd.document_id, cmd.agent)
    if cmd.command == "search":
        return store.search(cmd.query, cmd.agent, govern=not cmd.passages_only)
    item = read_json(cmd.input)
    if cmd.command == "bind":
        return store.bind(item, cmd.agent)
    if cmd.command == "attach":
        handles = item["handles"][: item["rankedCount"]] if isinstance(item, dict) and "handles" in item else item
        return store.attach(cmd.query, [handles] if isinstance(handles, dict) else handles, cmd.agent)
    if isinstance(item, dict) and "handles" in item:
        return store.read_many(item["handles"], cmd.agent, library_revision=item["libraryRevision"])
    return store.read_many([item] if isinstance(item, dict) else item, cmd.agent)


def main():
    cmd = parser().parse_args()
    try:
        if cmd.command == "create":
            store = Projection.create(cmd.store, cmd.library, kind=cmd.kind, bound_agent=cmd.bound_agent)
        else:
            store = Projection(cmd.store, cmd.library)
        try:
            print(encoded(run(store, cmd)))
        finally:
            store.close()
    except (ApiError, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        error = exc.body() if isinstance(exc, ApiError) else {"error": {"code": "invalid_request", "message": str(exc)}}
        print(encoded(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
