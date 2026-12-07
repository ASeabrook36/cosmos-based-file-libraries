"""One identical original-source MCP tool for the historical theatre date comparison."""

import argparse
from pathlib import Path

from .dated_worksheet_mcp import DatedWorksheetLibrary
from .precise_worksheet_dates_mcp import PreciseWorksheetLibrary
from .section_mcp import Server, serve
from .worksheet_grid_mcp import WorksheetLibrary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--arm", choices=["plain", "dated_cells", "precise_dates"], required=True)
    a = p.parse_args()
    if a.arm == "plain":
        library = WorksheetLibrary(a.corpus, "plain")
    elif a.arm == "dated_cells":
        library = DatedWorksheetLibrary(a.corpus)
    else:
        library = PreciseWorksheetLibrary(a.corpus)
    server = Server(library)
    server.tools = {"search_passages": server.tools["search_passages"]}
    serve(server)


if __name__ == "__main__":
    main()
