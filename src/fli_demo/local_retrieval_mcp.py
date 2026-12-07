"""Search an offline source library with a single MCP tool and revision-bound original evidence."""

import argparse
from pathlib import Path

from .section_mcp import DEFAULT_CORPUS, Server, serve
from .source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary
from .source_view import compact

MODES = ("plain", "local_context", "context", "governing_context", "row_context", "row_first")


def make_library(corpus, arm):
    if arm in ("row_context", "row_first"):
        from .table_search_mcp import TableLibrary

        return TableLibrary(corpus, arm)
    if arm == "governing_context":
        from .governing_context import GoverningContext

        lib = ContextLibrary(corpus, "context")
        lib.context = GoverningContext(lib.context)
        return lib
    return ContextLibrary(corpus, arm)


class RetrievalServer(Server):
    def __init__(self, corpus, arm, presentation="raw", max_searches=None):
        super().__init__(make_library(corpus, arm))
        _, props, required = self.tools["search_passages"]
        self.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
        if presentation not in ("raw", "compact"):
            raise ValueError("Unknown source presentation")
        self.presentation = presentation
        self.remaining = max_searches

    def call(self, name, args):
        if self.remaining == 0:
            raise ValueError("Search allowance reached. Answer from the source evidence already delivered.")
        packet = super().call(name, args)
        if self.remaining is not None:
            self.remaining -= 1
        return compact(packet) if self.presentation == "compact" else packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=MODES, default="context")
    parser.add_argument("--presentation", choices=("raw", "compact"), default="raw")
    parser.add_argument("--max-searches", type=int)
    args = parser.parse_args()
    if args.max_searches is not None and args.max_searches < 1:
        parser.error("--max-searches must be positive")
    try:
        server = RetrievalServer(args.corpus, args.arm, args.presentation, args.max_searches)
        serve(server)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Cannot read local source library: {exc}\n")


if __name__ == "__main__":
    main()
