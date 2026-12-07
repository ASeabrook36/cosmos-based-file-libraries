"""Expose a single identical passage-search schema to the fixed-packet historical edition study."""

import argparse
from pathlib import Path

from .indexed_library_mcp import IndexedServer
from .section_mcp import Server, serve


class OriginalPassages(Server):
    """Expose each backend's citable source records in the same one-search envelope."""

    def __init__(self, backend):
        super().__init__(backend.library)
        self.backend = backend
        self.tools = {"search_passages": backend.tools["search_passages"]}

    def call(self, name, args):
        if name not in self.tools:
            raise ValueError("This comparison allows one passage-search tool")
        packet = self.backend.call(name, args)
        return {"kind": packet["kind"], "sources": packet["sources"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", required=True, choices=("passages", "indexed", "tabular"))
    parser.add_argument("--corpus", required=True, type=Path)
    args = parser.parse_args()
    if args.arm == "tabular":
        from .tabular_library_mcp import TabularServer

        server = TabularServer(args.corpus, args.arm)
    else:
        server = IndexedServer(args.corpus, args.arm)
    serve(OriginalPassages(server))


if __name__ == "__main__":
    main()
