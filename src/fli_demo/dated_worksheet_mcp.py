"""Place original cell values beside their dated column paths when both the row and a year were named."""

import argparse
import json
import re
from pathlib import Path

from .section_mcp import Server, encoded, serve
from .worksheet_grid_mcp import ENTRY, WorksheetLibrary, label_hits, words

YEAR = re.compile(r"(?<![\w$£€])(?:18|19|20|21)\d{2}(?![\w%])")
NON_OBSERVATION_YEAR = re.compile(
    r"\b(?:vintage|edition|release|publication|published|workbook|file|fiscal year|fy)"
    r"(?:\s+(?:of|in|from))?\s*[:\-]?\s*(?:18|19|20|21)\d{2}\b|"
    r"\b(?:18|19|20|21)\d{2}\s+(?:(?-i:[A-Z]{2,8})\s+)?(?:vintage|edition|release|publication|workbook|file)\b|"
    r"(?:[$£€]\s*|\b(?:not|except|excluding|ticket|voucher|invoice|identifier|code)\s+(?:number\s+)?#?\s*)"
    r"(?:18|19|20|21)\d{2}\b",
    re.I,
)
MAX_BOUND_CELLS = 32
MAX_ADDITION_BYTES = 6400


class DatedWorksheetLibrary(WorksheetLibrary):
    def __init__(self, corpus):
        super().__init__(corpus, "grid_paths")
        self.dated_columns = {}
        for doc, grid in self.grids.items():
            columns = []
            for column, anchors in grid["columnPaths"].items():
                labels = [self.cells[doc][anchor] for anchor in anchors]
                years = set(YEAR.findall(" ".join(labels)))
                if years and column != grid["keyColumn"]:
                    columns.append((column, anchors, labels, years))
            self.dated_columns[doc] = columns

    def search(self, query, *, sections=False):
        packet = super().search(query, sections=sections)
        years = set(YEAR.findall(NON_OBSERVATION_YEAR.sub(" ", query)))
        labels = label_hits(query, self.labels)
        if not years or not labels:
            return packet
        rows = []
        count = 0
        extra_bytes = 0
        for source in packet["sources"]:
            doc = source["document"]
            grid = self.grids.get(doc)
            bindings = []
            if grid:
                for n in range(source["start_line"], source["end_line"] + 1):
                    label = grid["rowLabels"].get(str(n))
                    if not label or words(label) not in labels:
                        continue
                    printed = dict(ENTRY.findall(self.owners[doc, n].document.lines[n - 1]))
                    for column, anchors, headings, dates in self.dated_columns[doc]:
                        cell = column + str(n)
                        if dates <= years and cell in printed:
                            bindings.append(
                                {
                                    "cell": cell,
                                    "value": json.loads(printed[cell]),
                                    "rowLabel": label,
                                    "headerCells": anchors,
                                    "printedHeaders": headings,
                                }
                            )
            if bindings:
                count += len(bindings)
                extra = {"valuesUnderNamedYears": bindings}
                extra_bytes += len(encoded(extra).encode())
                if count > MAX_BOUND_CELLS or extra_bytes > MAX_ADDITION_BYTES:
                    return packet
                source = {**source, **extra}
            rows.append(source)
        return {**packet, "sources": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=("plain", "grid_paths", "dated_cells"), default="dated_cells")
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--explain", metavar="QUESTION")
    opts = parser.parse_args()
    library = (
        DatedWorksheetLibrary(opts.corpus) if opts.arm == "dated_cells" else WorksheetLibrary(opts.corpus, opts.arm)
    )
    if opts.explain:
        print(encoded(library.search(opts.explain)))
    else:
        server = Server(library)
        server.tools = {"search_passages": server.tools["search_passages"]}
        serve(server)


if __name__ == "__main__":
    main()
