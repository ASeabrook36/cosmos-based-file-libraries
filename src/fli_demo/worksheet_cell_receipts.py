"""Attach optional, content-addressed citations to fully identified cells actually shown to a reader."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from openpyxl.utils import column_index_from_string, range_boundaries

from .section_mcp import encoded, serve
from .worksheet_cells_mcp import CellServer
from .worksheet_grid import project
from .worksheet_grid_mcp import ENTRY

MODES = ("ordinary", "cell_receipts")
TAG = re.compile(r"\[(cell-[0-9a-f]{16})\]")
TAG_LIKE = re.compile(r"(?i)\[\s*cell-[^]\n]{0,64}\]?|\bcell-[0-9a-f]{16}\b")
ADDRESS = re.compile(r"([A-Z]+)([1-9]\d*)")
CUE = (
    " When cellCitations supplies a token for a specific workbook and cell, cite that exact bracketed token at "
    "the matching claim. It expands to original row, header, title and release source lines for that cell."
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def handle(body):
    data = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "cell-" + sha(data)[:16]


def anchors(line):
    return [(ref, json.loads(value)) for ref, value in ENTRY.findall(line)]


def path_for(column, numbers, header_anchors):
    """Every physical header layer must cover the cell exactly once, including vertical merges."""
    col = column_index_from_string(column)
    path = []
    for row in numbers:
        matches = [(ref, value) for ref, value, (a, b, c, d) in header_anchors if a <= col <= c and b <= row <= d]
        if len(matches) != 1 or not matches[0][1]:
            return []
        if not path or path[-1] != matches[0]:
            path.append(matches[0])
    return path


def references(doc, lines):
    ranges = []
    for row in sorted(set(lines)):
        if ranges and ranges[-1][1] + 1 == row:
            ranges[-1][1] = row
        else:
            ranges.append([row, row])
    return [f"{doc}:L{a}-L{b}" for a, b in ranges]


class CellReceiptServer(CellServer):
    def __init__(self, corpus, mode="cell_receipts", max_calls=4):
        if mode not in MODES:
            raise ValueError("Unknown cell citation mode")
        super().__init__(corpus, "cells", max_calls)
        self.enabled = mode == "cell_receipts"
        self.verified = set()
        for doc, grid in self.library.grids.items():
            filename = grid["workbook"]
            if Path(filename).name != filename or filename in (".", ".."):
                raise ValueError("Invalid original workbook name")
            original = corpus.parent / "originals" / filename
            if original.is_file():
                if sha(original.read_bytes()) != grid["workbookSHA256"]:
                    raise ValueError("Original workbook digest differs from worksheet profile")
                source, original_grid = project(original)
                if original_grid != grid or sha(source.encode()) != grid["sourceSHA256"]:
                    raise ValueError("Worksheet profile differs from verified original coordinates")
                self.verified.add(doc)
        for name in ("search_worksheet", "read_worksheet_cells"):
            if name in self.tools:
                desc, properties, required = self.tools[name]
                self.tools[name] = desc + CUE, properties, required

    def visible(self, packet):
        """Read only original text in this single packet. Validate revision, text and contiguity first."""
        visible = defaultdict(dict)
        for src in packet["sources"]:
            doc, start, end = src["document"], src["start_line"], src["end_line"]
            if doc not in self.verified:
                continue
            grid = self.library.grids[doc]
            owner = self.library.owners[doc, start]
            if src["source_sha256"] != grid["sourceSHA256"] or src["text"] != owner.document.read(start, end):
                raise ValueError("Delivered worksheet text or revision disagrees with the source")
            lines = src["text"].splitlines()
            if len(lines) != end - start + 1:
                raise ValueError("Worksheet lines differ from their delivered range")
            visible[doc].update((n, anchors(line)) for n, line in enumerate(lines, start))
        return visible

    def bindings(self, packet):
        page = None
        if packet["kind"] == "worksheet_cells":
            page = {(v["workbook"], v["cell"]): v for v in packet["cells"]}
            if len(page) != len(packet["cells"]):
                raise ValueError("Duplicate cells in worksheet page")
        bound = {}
        for doc, rows in self.visible(packet).items():
            grid = self.library.grids[doc]
            key = grid["keyColumn"]
            header_rows = range(grid["headerRows"][0], grid["headerRows"][1] + 1)
            scope_rows = [*grid["titleRows"], *grid["dateRows"]]
            if (
                not grid["titleRows"]
                or not grid["dateRows"]
                or any(not rows.get(r) for r in [*scope_rows, *header_rows])
            ):
                continue
            headers = [(ref, val, range_boundaries(ref)) for n in header_rows for ref, val in rows[n]]
            paths = {col: path_for(col, header_rows, headers) for col in grid["columnPaths"]}
            paths = {col: p for col, p in paths.items() if p and [ref for ref, _ in p] == grid["columnPaths"][col]}
            if key not in paths:
                continue
            common = {k: grid[k] for k in ("workbook", "worksheet", "workbookSHA256", "sourceSHA256")}
            common.update(
                document=doc,
                title=[item for n in grid["titleRows"] for item in rows[n]],
                release=[item for n in grid["dateRows"] for item in rows[n]],
                rowHeaders=paths[key],
            )
            # Verify each cell against the column identities and literal row anchors before issuing it.
            for n, printed in rows.items():
                label = grid["rowLabels"].get(str(n))
                row_key = key + str(n)
                if label is None or [(r, v) for r, v in printed if r == row_key] != [(row_key, label)]:
                    continue
                if len({r for r, _ in printed}) != len(printed):
                    continue
                for address, value in printed:
                    m = ADDRESS.fullmatch(address)
                    if not m or int(m[2]) != n or m[1] == key or m[1] not in paths or value in ("", None):
                        continue
                    path = paths[m[1]]
                    if page is not None:
                        item = page.get((doc, address))
                        if item is None:
                            continue
                        if (item["row"], item["value"], item["headers"], item["headerCells"]) != (
                            label,
                            value,
                            [v for _, v in path],
                            [r for r, _ in path],
                        ):
                            raise ValueError("Selected cell differs from its printed row or column")
                    body = {**common, "row": [row_key, label], "cell": [address, value], "headers": path}
                    name = handle(body)
                    numbers = [*scope_rows, n, *(range_boundaries(r)[1] for r, _ in paths[key] + path)]
                    if name in bound and bound[name][0] != body:
                        raise ValueError("Cell receipt collision")
                    bound[name] = (body, references(doc, numbers))
        return bound

    @staticmethod
    def index(bindings):
        docs = {}
        for name, (body, _) in bindings.items():
            meta = docs.setdefault(
                body["document"], {k: body[k] for k in ("workbook", "worksheet", "workbookSHA256", "sourceSHA256")}
            )
            meta.setdefault("cells", {})[body["cell"][0]] = "[" + name + "]"
        return docs

    def call(self, name, args):
        packet = super().call(name, args)
        if name == "read_worksheet_cells":
            # The base tool reuses its private header-path lists. A returned packet must own its copy.
            packet = {**packet, "cells": [{**v, "headerCells": list(v["headerCells"])} for v in packet["cells"]]}
        if self.enabled and name != "search_passages":
            index = self.index(self.bindings(packet))
            if index:
                packet = {**packet, "cellCitations": index}
        return packet

    def resolve(self, answer, packets):
        """Expand only explicit, delivered, content-verified tokens in their original positions."""
        mapping = {}
        for packet in packets:
            if "cellCitations" not in packet:
                continue
            bound = self.bindings(packet)
            if packet["cellCitations"] != self.index(bound):
                raise ValueError("Delivered cell citations differ from verified native cells")
            for name, (body, refs) in bound.items():
                if name in mapping and mapping[name] != (body, refs):
                    raise ValueError("Conflicting source bindings for the same handle")
                mapping[name] = body, refs
        used = []

        def expand(match):
            k = match[1]
            if k not in mapping:
                return match[0]
            used.append(k)
            body, refs = mapping[k]
            locator = f"(worksheet cell {body['cell'][0]})"
            return " ".join(["[" + ref + "]" for ref in refs] + [locator])

        rendered = TAG.sub(expand, answer)
        return rendered, used, "Unknown or malformed cell citation" if TAG_LIKE.search(rendered) else None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, default="cell_receipts")
    p.add_argument("--max-calls", type=int, default=4)
    p.add_argument("--request", type=json.loads)
    a = p.parse_args()
    server = CellReceiptServer(a.corpus, a.mode, a.max_calls)
    if a.request:
        print(encoded(server.call(a.request["name"], a.request["arguments"])))
    else:
        serve(server)


if __name__ == "__main__":
    main()
