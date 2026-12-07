"""Experimental proximity control with the same extra source-token allowance as the structure reader."""

import argparse
from pathlib import Path

import tiktoken

from fli_demo.section_mcp import DEFAULT_CORPUS, Server, encoded, serve
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES, Line, source_groups
from fli_demo.source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary

ENC = tiktoken.get_encoding("cl100k_base")


def size(rows):
    return sum(len(ENC.encode(row["text"], disallowed_special=())) for row in rows)


class ProximityLibrary(ContextLibrary):
    def __init__(self, corpus):
        super().__init__(corpus, "context")
        self.line_owners = {(s.document.name, n): s for s in self.sections.values() for n in range(s.start, s.end + 1)}

    def search(self, query, *, sections=False):
        packet, reasons = self.packet(query)
        if not reasons:
            return packet
        base, structure = packet["sources"][: -len(reasons)], packet["sources"][-len(reasons) :]
        budget = size(structure)
        covered = {(r["document"], n) for r in base for n in range(r["start_line"], r["end_line"] + 1)}
        chosen, rows = {}, []
        for distance in range(1, 33):
            for r in base:
                for n in (r["start_line"] - distance, r["end_line"] + distance):
                    key = (r["document"], n)
                    section = self.line_owners.get(key)
                    if not section or key in covered or key in chosen:
                        continue
                    line = Line(section, n)
                    if not line.text.strip():
                        continue
                    trial = {**chosen, key: (line, "nearby", r["citation"])}
                    spans = source_groups(trial, covered)
                    if len(spans) > MAX_EXTRA_RANGES:
                        continue
                    proposed = [begin.section.evidence(begin.number, end) for begin, end, _ in spans]
                    if sum(len(s["text"].encode()) for s in proposed) > MAX_EXTRA_TEXT_BYTES:
                        continue
                    if sum(len(encoded(s).encode()) + 1 for s in proposed) > MAX_EXTRA_BYTES:
                        continue
                    length = size(proposed)
                    if length <= budget:
                        chosen, rows = trial, proposed
                        if length == budget:
                            return {**packet, "sources": base + rows}
        return {**packet, "sources": base + rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=("plain", "local_context", "context", "nearby"), required=True)
    args = parser.parse_args()
    lib = ProximityLibrary(args.corpus) if args.arm == "nearby" else ContextLibrary(args.corpus, args.arm)
    rpc = Server(lib)
    _, props, required = rpc.tools["search_passages"]
    rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
    serve(rpc)


if __name__ == "__main__":
    main()
