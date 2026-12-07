"""Read exact worksheet cells together with the printed row, enclosing headers, title and release date."""

import argparse
import json
import re
from pathlib import Path

from .section_discovery import Library
from .section_mcp import QUERY, Server, encoded, serve
from .source_context_mcp import SEARCH_DESCRIPTION
from .worksheet_grid_mcp import ENTRY, WorksheetLibrary, words

MODES = ("passages", "worksheet", "cells")
PAGE = 24
ARRAY = {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "string", "minLength": 1}}


def strings(args, key):
    values = args.get(key, [])
    if key in args and (
        not isinstance(values, list)
        or not 1 <= len(values) <= 12
        or not all(isinstance(v, str) and 0 < len(v.strip()) <= 120 for v in values)
    ):
        raise ValueError(f"{key} requires 1–12 nonempty strings, each up to 120 characters")
    return values


class CellServer(Server):
    def __init__(self, corpus, mode="cells", max_calls=None):
        if mode not in MODES or (max_calls is not None and (type(max_calls) is not int or max_calls < 1)):
            raise ValueError("Invalid worksheet mode or call limit")
        super().__init__(WorksheetLibrary(corpus, "grid_paths"))
        self.tools = {"search_passages": (SEARCH_DESCRIPTION, {"query": QUERY}, ["query"])}
        self.remaining = max_calls
        if mode != "passages":
            self.tools["search_worksheet"] = (
                "Find printed worksheet rows for the question and return the original rows, headers, release dates "
                "and the ordered header path of each column.",
                {"query": QUERY},
                ["query"],
            )
        if mode == "cells" and self.library.grids:
            self.tools["read_worksheet_cells"] = (
                "Read exact values bound to a printed row label, workbook and ordered header path. Scope by workbook "
                "to distinguish editions. Optional columns accepts physical letters; optional header_filters accepts "
                "phrases of words from any level of the printed headers, e.g. ['2024 percent']. All words of one "
                "phrase must match, and any phrase qualifies. Omit both to see every column. Use nextOffset for more.",
                {
                    "row": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 120,
                        "description": "Exact printed row name.",
                    },
                    "workbooks": {**ARRAY, "items": {"type": "string", "enum": sorted(self.library.grids)}},
                    "columns": {**ARRAY, "items": {"type": "string", "pattern": "^[A-Za-z]{1,3}$"}},
                    "header_filters": ARRAY,
                    "offset": {"type": "integer", "minimum": 0},
                },
                ["row"],
            )

    def call(self, name, args):
        if name not in self.tools:
            raise ValueError("Unknown worksheet tool")
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid arguments for " + name)
        if self.remaining == 0:
            raise ValueError("Retrieval allowance reached")
        if name == "read_worksheet_cells":
            packet = self.read_cells(args)
        else:
            query = args["query"]
            if not isinstance(query, str) or not query.strip() or len(query) > QUERY["maxLength"]:
                raise ValueError("Expected a nonempty search within the query limit")
            packet = Library.search(self.library, query) if name == "search_passages" else self.library.search(query)
        if self.remaining is not None:
            self.remaining -= 1
        return packet

    def read_cells(self, args):
        row, offset = args["row"], args.get("offset", 0)
        if not isinstance(row, str) or len(row) > 120 or not words(row):
            raise ValueError("Provide an exact printed row label")
        if type(offset) is not int or offset < 0:
            raise ValueError("Provide a nonnegative cell offset")
        workbooks = set(strings(args, "workbooks")) or set(self.library.grids)
        if workbooks - self.library.grids.keys():
            raise ValueError("Unknown workbook; use an identifier listed in workbooks")
        columns = {v.upper() for v in strings(args, "columns")}
        if any(not re.fullmatch(r"[A-Z]{1,3}", v) for v in columns):
            raise ValueError("Columns must be printed Excel letters")
        filters = [set(words(v)) for v in strings(args, "header_filters")]
        if any(not f for f in filters):
            raise ValueError("A header filter needs at least one printed word")
        matches = sorted((doc, n) for doc, n in self.library.postings.get(words(row), ()) if doc in workbooks)
        catalog, values, locs = {}, [], set()
        for doc, n in matches:
            grid = self.library.grids[doc]
            section = self.library.owners[doc, n]
            printed = {ref: json.loads(q) for ref, q in ENTRY.findall(section.document.lines[n - 1])}
            scope = [*grid["titleRows"], *range(grid["headerRows"][0], grid["headerRows"][1] + 1), *grid["dateRows"]]
            locs.update((doc, i) for i in scope)
            for column, anchors in grid["columnPaths"].items():
                if column == grid["keyColumn"]:
                    continue
                headers = [self.library.cells[doc][ref] for ref in anchors]
                catalog.setdefault(doc, {})[column] = headers
                if columns and column not in columns:
                    continue
                if filters and not any(f <= set(words(" ".join(headers))) for f in filters):
                    continue
                address = column + str(n)
                values.append(
                    (
                        doc,
                        n,
                        {
                            "workbook": doc,
                            "cell": address,
                            "row": grid["rowLabels"][str(n)],
                            "headers": headers,
                            "headerCells": anchors,
                            "value": printed.get(address),
                            "citation": f"{doc}:L{n}",
                        },
                    )
                )
        if offset > len(values):
            raise ValueError("Cell offset exceeds the result count")
        page = values[offset : offset + PAGE]
        locs.update((doc, n) for doc, n, _ in page)
        sources = self.library._sources(locs)
        result = {
            "kind": "worksheet_cells",
            "matchingRows": len(matches),
            "matchingCells": len(values),
            "nextOffset": offset + len(page) if offset + len(page) < len(values) else None,
            "cells": [entry for _, _, entry in page],
            "sources": sources,
        }
        if matches and not values:
            result["availableColumns"] = catalog
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--mode", choices=MODES, default="cells")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--request", type=json.loads, help="Run a single JSON object with name and arguments locally")
    args = parser.parse_args()
    server = CellServer(args.corpus, args.mode, args.max_calls)
    if args.request:
        print(encoded(server.call(args.request["name"], args.request["arguments"])))
    else:
        serve(server)


if __name__ == "__main__":
    main()
