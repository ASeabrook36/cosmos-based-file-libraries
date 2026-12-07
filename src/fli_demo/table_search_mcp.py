"""Opt-in local table row retrieval with original column, heading and date evidence."""

import argparse
from pathlib import Path

from .section_discovery import Library
from .section_mcp import DEFAULT_CORPUS, Server, encoded, serve
from .source_context import source_groups
from .source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary
from .table_search import TableIndex, select_rows

ARMS = ("plain", "context", "row_context", "row_first")


class TableLibrary(ContextLibrary):
    def __init__(self, corpus, arm):
        if arm not in ARMS:
            raise ValueError("Unknown table search mode")
        super().__init__(corpus, "plain" if arm == "plain" else "context")
        self.policy = arm
        self.row_index = TableIndex(self.context, self.db) if arm in {"row_context", "row_first"} else None

    def packet(self, query):
        if self.row_index is None:
            return super().packet(query)
        if self.policy == "row_first":
            chosen = select_rows(self.row_index, self.context, query, {}, set(), limit=6)
            if chosen:
                return self.serialize([], chosen, set())
            return super().packet(query)
        base = Library.search(self, query)["sources"]
        covered = {(r["document"], n) for r in base for n in range(r["start_line"], r["end_line"] + 1)}
        chosen = self.context.attachments(base, query)
        select_rows(self.row_index, self.context, query, chosen, covered)
        return self.serialize(base, chosen, covered)

    @staticmethod
    def serialize(base, selected, covered):
        sources, reasons = list(base), []
        for line, end, selection in source_groups(selected, covered):
            source = line.section.evidence(line.number, end)
            sources.append(source)
            reasons.append(
                {
                    "citation": source["citation"],
                    "selectedLines": [{"line": n, "relation": r, "origin": a} for n, r, a in selection],
                }
            )
        return {"kind": "source_passages", "sources": sources}, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=ARMS, default="row_context")
    parser.add_argument("--explain", metavar="QUERY")
    args = parser.parse_args()
    lib = TableLibrary(args.corpus, args.arm)
    if args.explain is not None:
        packet, reasons = lib.packet(args.explain)
        print(encoded({"result": packet, "selections": reasons}))
        return
    rpc = Server(lib)
    _, props, required = rpc.tools["search_passages"]
    rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
    serve(rpc)


if __name__ == "__main__":
    main()
