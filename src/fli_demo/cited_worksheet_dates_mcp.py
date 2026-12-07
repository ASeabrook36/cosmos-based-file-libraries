"""Resolve one citation on an automatically selected worksheet value to its original cell and date headers."""

import argparse
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from openpyxl.utils import range_boundaries

from .precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from .section_mcp import Server, encoded, serve
from .worksheet_cell_receipts import ADDRESS, TAG, anchors, handle
from .worksheet_grid import digest, project


class CitedWorksheetDatesServer(Server):
    def __init__(self, corpus, *, originals=None):
        corpus = Path(corpus)
        super().__init__(PreciseWorksheetLibrary(corpus))
        _, props, required = self.tools["search_passages"]
        self.tools = {
            "search_passages": (
                "Search local source passages. A dated worksheet value may include one citation for its cell "
                "and ordered date headers. Cite original line ranges for other claims.",
                props,
                required,
            ),
            "resolve_cell_citation": (
                "Open an exact cell citation returned by this session. It identifies the original value, row label "
                "and ordered worksheet headers. Original line citations can also be used.",
                {"citation": {"type": "string", "description": "Copy the bracketed citation from a dated value."}},
                ["citation"],
            ),
        }
        self.verified = set()
        self.issued = {}
        for doc, grid in self.library.grids.items():
            name = grid["workbook"]
            if not isinstance(name, str) or Path(name).name != name or name in (".", ".."):
                raise ValueError("Invalid original workbook filename")
            folder = Path(originals) if originals is not None else corpus.parent / "originals"
            path = folder / name
            if originals is None and not folder.exists():
                path = corpus.parent / name
            if not path.is_file():
                continue
            if path.is_symlink() or digest(path.read_bytes()) != grid["workbookSHA256"]:
                raise ValueError(f"Original workbook differs from its worksheet revision: {name}")
            try:
                source, actual = project(path)
            except ValueError as exc:
                if str(exc) != "Supply the native header rows and row-key column for this worksheet":
                    raise
                source, actual = project(path, header_rows=grid["headerRows"], key_column=grid["keyColumn"])
            if actual != grid or digest(source.encode()) != grid["sourceSHA256"]:
                raise ValueError(f"Original workbook differs from the worksheet profile or source: {name}")
            self.verified.add(doc)

    def handle(self, message):
        response = super().handle(message)
        if response and "instructions" in response.get("result", {}):
            response["result"]["instructions"] = (
                "Search the local library. Cite the exact cell citation on a dated worksheet value or "
                "the delivered original source line ranges."
            )
        return response

    def opened_lines(self, sources):
        lines = {}
        for src in sources:
            doc, start, end = src["document"], src["start_line"], src["end_line"]
            original = self.library.owners[doc, start].document
            if src["source_sha256"] != original.sha256 or src["text"] != original.read(start, end):
                raise ValueError("Delivered worksheet differs from the pinned original")
            for n in range(start, end + 1):
                lines[n] = dict(anchors(original.lines[n - 1]))
        return lines

    def bind(self, doc, src, item, lines):
        grid = self.library.grids[doc]
        address = item["cell"]
        match = ADDRESS.fullmatch(address)
        if not match:
            raise ValueError("Invalid worksheet cell address")
        column, row = match[1], int(match[2])
        row_cell = grid["keyColumn"] + str(row)
        if not src["start_line"] <= row <= src["end_line"]:
            raise ValueError("Cell is outside the delivered row")
        refs = grid["columnPaths"][column]
        row_refs = grid["columnPaths"][grid["keyColumn"]]
        needed = {row}
        heads = []
        row_heads = []
        for dest, coordinates in ((heads, refs), (row_heads, row_refs)):
            for ref in coordinates:
                n = range_boundaries(ref)[1]
                if ref not in lines.get(n, {}):
                    return None
                dest.append([ref, lines[n][ref]])
                needed.add(n)
        value, label = lines[row][address], lines[row][row_cell]
        if (value, label, refs, [v for _, v in heads]) != (
            item["value"],
            item["rowLabel"],
            item["headerCells"],
            item["printedHeaders"],
        ):
            raise ValueError("Selected cell differs from native row and headers")
        body = {k: grid[k] for k in ("workbook", "worksheet", "workbookSHA256", "sourceSHA256")}
        body.update(document=doc, cell=[address, value], row=[row_cell, label], headers=heads, rowHeaders=row_heads)
        for field, numbers in (("title", grid["titleRows"]), ("release", grid["dateRows"])):
            body[field] = [[ref, value] for n in numbers if n in lines for ref, value in lines[n].items()]
            needed.update(n for n in numbers if n in lines)

        # A reference stays inside a delivered passage even if a later query groups its excerpts differently.
        spans = [f"{doc}:L{n}-L{n}" for n in sorted(needed)]
        token = "[" + handle(body) + "]"
        return token, {**body, "citation": token, "references": spans}

    def call(self, name, args):
        if name == "resolve_cell_citation":
            if not isinstance(args, dict) or set(args) != {"citation"}:
                raise ValueError("Supply one cell citation")
            token = args["citation"]
            if not isinstance(token, str) or not TAG.fullmatch(token) or token not in self.issued:
                raise ValueError("Unknown or stale cell citation in this session")
            return deepcopy(self.issued[token])

        packet = super().call(name, args)
        groups = defaultdict(list)
        for source in packet["sources"]:
            if source["document"] in self.verified:
                groups[source["document"]].append(source)
        new = {}
        for doc, sources in groups.items():
            hints = [(s, x) for s in sources for x in s.get("valuesUnderRequestedDates", ())]
            if not hints:
                continue
            lines = self.opened_lines(sources)
            for src, item in hints:
                item["headerCells"] = list(item["headerCells"])
                item["printedHeaders"] = list(item["printedHeaders"])
                binding = self.bind(doc, src, item, lines)
                if binding:
                    token, proof = binding
                    previous = new.get(token, self.issued.get(token))
                    if previous and previous != proof:
                        raise ValueError("Conflicting cell citation")
                    new[token] = proof
                    item["citation"] = token
        self.issued.update(new)
        return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--originals", type=Path)
    p.add_argument("--explain", metavar="QUESTION")
    args = p.parse_args()
    server = CitedWorksheetDatesServer(args.corpus, originals=args.originals)
    if args.explain is not None:
        print(encoded(server.call("search_passages", {"query": args.explain})))
    else:
        serve(server)


if __name__ == "__main__":
    main()
