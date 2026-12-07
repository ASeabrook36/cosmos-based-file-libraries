"""A local MCP file library with automatic structural evidence and optional source navigation."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

from .governing_context import GoverningContext
from .publisher_metadata import declared_edition
from .section_discovery import QUERY_CHARS, Library
from .section_mcp import QUERY, Server, encoded, serve
from .source_context import Line, SourceContext, source_groups
from .source_context_mcp import SEARCH_DESCRIPTION

CITE = re.compile(r"(.+):L([1-9]\d*)(?:[-–]L?([1-9]\d*))?")
COPY = {"type": "string", "description": "An original filename:Lx-Ly citation from a previous result."}
MODES = ("search", "adaptive", "library")


def covered(sources):
    return {(s["document"], n) for s in sources for n in range(s["start_line"], s["end_line"] + 1)}


def materialize(selection, present):
    return [begin.section.evidence(begin.number, end) for begin, end, _ in source_groups(selection, present)]


class FileLibraryServer(Server):
    def __init__(self, corpus: Path, mode="library", max_calls=None):
        if mode not in MODES or (max_calls is not None and (type(max_calls) is not int or max_calls < 1)):
            raise ValueError("Invalid reader mode or call limit")
        super().__init__(Library(corpus, "passages"))
        self.corpus = corpus
        self.local = SourceContext(self.library.sections.values())
        self.governing = None
        self.grid = None
        self.keys = None
        self.time_source = None
        self.remaining = max_calls
        self.history = {}
        self.declarations = {}
        self.owners = {}
        for s in self.library.sections.values():
            for number in range(s.start, s.end + 1):
                self.owners[s.document.name, number] = s
            if s.document.name not in self.declarations:
                self.declarations[s.document.name] = declared_edition(s.document.lines)

        self.tools = {"search_passages": (SEARCH_DESCRIPTION, {"query": QUERY}, ["query"])}
        if mode != "search":
            self.tools.update(
                {
                    "open_section": (
                        "Read the original authored section containing a previous citation, including related rules "
                        "and exceptions. Long sections are paged. Use next_start_line to continue.",
                        {"citation": COPY, "start_line": {"type": "integer", "minimum": 1}},
                        ["citation"],
                    ),
                    "inspect_context": (
                        "Look up original governing dates, editions or register rows for a previous passage. Supply a "
                        "query if a particular date or part of the question matters. Cite the original results.",
                        {"citation": COPY, "query": QUERY},
                        ["citation"],
                    ),
                }
            )
        if mode == "library":
            self._enable_source_tools()

    def _enable_source_tools(self):
        if self.local.tables:
            from .table_lookup import ExactRows
            from .table_lookup_mcp import LOOKUP
            from .table_search import TableIndex

            self.keys = ExactRows(TableIndex(self.local, self.library.db))
            if self.keys.fields:
                labels = ", ".join(sorted(self.keys.fields))
                self.tools["lookup_rows"] = (
                    "Find every matching original row for an exact identifier. Preserve leading zeros. "
                    "Compare the labeled columns. Continue with nextOffset and resultId if needed. "
                    "Indexed fields: " + labels,
                    LOOKUP,
                    ["field", "value"],
                )
        manifest = self.corpus.parent / "provenance"
        if any((manifest / (name + ".grid.json")).is_file() for name in self.declarations):
            from .worksheet_grid_mcp import WorksheetLibrary

            self.grid = WorksheetLibrary(self.corpus, "grid_paths")
            self.tools["search_worksheet"] = (
                "Search printed worksheet row labels and obtain each column's path through merged headers, "
                "including the original row, edition and source references.",
                {"query": QUERY},
                ["query"],
            )
        certificate = manifest / "compute-sources.json"
        if certificate.exists() and shutil.which("zic"):
            metadata = json.loads(certificate.read_bytes())
            if metadata.get("schema") == "fli.tz-source-closure.v1":
                from .tz_mcp import TimeServer

                self.time_source = TimeServer(self.corpus.parent, compute=True)
                desc, fields, required = self.time_source.tools["convert_time"]
                self.tools["convert_time"] = (
                    desc + " Releases: " + ", ".join(sorted(metadata["releases"])),
                    fields,
                    required,
                )

    def _local_context(self, query):
        base = self.library.search(query)["sources"]
        present = covered(base)
        chosen = self.local.attachments(base, query, governing=False)
        # The automatic packet carries physically owned labels and statements. Cross-document joins are on demand.
        for line, relation, origin in self.local.attachments(base, query).values():
            if relation == "local_effective_statement":
                self.local._add(chosen, present, [line], relation, origin)
        for item in base:
            name = item["document"]
            extra = []
            declaration = self.declarations[name]
            if declaration:
                extra.append(declaration.line)
            if self.grid and (grid := self.grid.grids.get(name)):
                if any(str(n) in grid["rowLabels"] for n in range(item["start_line"], item["end_line"] + 1)):
                    start, end = grid["headerRows"]
                    extra.extend([*grid["titleRows"], *range(start, end + 1), *grid["dateRows"]])
            lines = [Line(self.owners[name, n], n) for n in extra]
            self.local._add(chosen, present, lines, "printed_source_metadata", item["citation"])
        return {"kind": "source_passages", "sources": [*base, *materialize(chosen, present)]}

    def _anchor(self, citation):
        if not isinstance(citation, str) or not (m := CITE.fullmatch(citation)):
            raise ValueError("Copy a delivered filename:Lx-Ly citation")
        name, first, last = m[1], int(m[2]), int(m[3] or m[2])
        for row, query in reversed(self.history.values()):
            if row["document"] == name and row["start_line"] <= first <= last <= row["end_line"]:
                return self.library.sections[row["reference"]].evidence(first, last), query
        raise ValueError("Citation is outside the original evidence delivered in this session")

    def call(self, name, args):
        if name not in self.tools:
            raise ValueError("Unknown tool for this library")
        _, fields, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - fields.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid arguments for " + name)
        if self.remaining == 0:
            raise ValueError("Retrieval allowance reached")
        query = args.get("query", "")
        if "query" in args and (not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS):
            raise ValueError("Enter a nonempty question within the search limit")
        if name == "search_passages":
            packet = self._local_context(query)
        elif name == "lookup_rows":
            packet = self.keys.lookup(
                args["field"],
                args["value"],
                self.local,
                year=args.get("fiscal_year"),
                table=args.get("table"),
                offset=args.get("offset", 0),
                expected=args.get("expected_result"),
            )
            packet["boundCells"] = self.keys.bound_values(packet)
        elif name == "search_worksheet":
            packet = self.grid.search(query)
        elif name == "convert_time":
            packet = self.time_source.call(name, args)
        else:
            anchor, prior_query = self._anchor(args["citation"])
            query = query or prior_query
            if name == "open_section":
                packet = self.library.read(anchor["reference"], args.get("start_line"))
            else:
                if self.governing is None:
                    self.governing = GoverningContext(self.local)
                chosen = self.governing.attachments([anchor], query)
                extra = materialize(chosen, covered([anchor]))
                packet = {"kind": "source_passages", "sources": [anchor, *extra], "additionalRanges": len(extra)}
        for row in packet.get("sources", []):
            self.history[row["citation"]] = (row, query)
        if self.remaining is not None:
            self.remaining -= 1
        return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--mode", choices=MODES, default="library")
    p.add_argument("--max-calls", type=int)
    p.add_argument("--list", action="store_true", help="Print available tools without starting the stdio server")
    p.add_argument(
        "--request", type=json.loads, help="Run a JSON array of local tool calls in order and print the results"
    )
    a = p.parse_args()
    try:
        server = FileLibraryServer(a.corpus, a.mode, a.max_calls)
        if a.list:
            print(encoded(server.tool_list()))
        elif a.request is not None:
            for item in a.request:
                print(encoded(server.call(item["name"], item["arguments"])))
        else:
            serve(server)
    except (ValueError, OSError) as exc:
        p.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
