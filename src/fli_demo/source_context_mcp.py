"""Read-only local passage search with original structural and applicability context."""

from __future__ import annotations

import argparse
from pathlib import Path

from .section_discovery import Library
from .section_mcp import DEFAULT_CORPUS, Server, encoded, serve
from .source_context import SourceContext, source_groups

ARMS = ("passages", "plain", "passage_only", "local_context", "context")
SEARCH_DESCRIPTION = "Search all documents for original source passages. Use the returned citation for supported facts."


class ContextLibrary(Library):
    def __init__(self, corpus: Path, arm: str = "context"):
        if arm not in ARMS:
            raise ValueError("Unknown source context mode")
        super().__init__(corpus, "passages")
        self.context_arm = arm
        self.context = SourceContext(self.sections.values()) if arm in {"context", "local_context"} else None

    def packet(self, query):
        result = super().search(query)
        first = result["sources"]
        additions = (
            self.context.attachments(first, query, governing=self.context_arm == "context") if self.context else {}
        )
        why = []
        covered = {(s["document"], n) for s in first for n in range(s["start_line"], s["end_line"] + 1)}
        for line, end, reasons in source_groups(additions, covered):
            item = line.section.evidence(line.number, end)
            result["sources"].append(item)
            why.append(
                {
                    "selection": [{"line": n, "origin": a, "relation": r} for n, r, a in reasons],
                    "citation": item["citation"],
                }
            )
        return result, why

    def search(self, query, *, sections=False):
        if sections:
            raise ValueError("This library supports passage search only")
        return self.packet(query)[0]


def server(corpus, arm):
    rpc = Server(ContextLibrary(corpus, arm))
    _, properties, required = rpc.tools["search_passages"]
    rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, properties, required)}
    return rpc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=ARMS, default="context")
    parser.add_argument(
        "--explain", metavar="QUERY", help="Print the source packet and how each supplement was selected"
    )
    args = parser.parse_args()
    try:
        rpc = server(args.corpus, args.arm)
        if args.explain is not None:
            packet, selected = rpc.library.packet(args.explain)
            print(encoded({"result": packet, "selections": selected}))
        else:
            serve(rpc)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Cannot search local library: {exc}\n")


if __name__ == "__main__":
    main()
