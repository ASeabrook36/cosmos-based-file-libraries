"""Serve the bounded native citation reader over MCP, or try one search in the terminal."""

import argparse
from pathlib import Path

from .compact_table_citations_mcp import COMPACT_HELP
from .native_table_citations_sparse import SparseNativeTableCitationServer
from .row_header_citations_mcp import annotated_sources
from .section_mcp import serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--originals", required=True, type=Path)
    parser.add_argument("--library-id", help="A persistent identity for this library")
    parser.add_argument("--search", help="Show the retrieved passages and their bounded citation labels")
    args = parser.parse_args()
    server = SparseNativeTableCitationServer(args.corpus, args.originals, library_id=args.library_id)
    try:
        if args.search is None:
            serve(server)
        else:
            packet = server.call("search_passages", {"query": args.search})
            if packet.get("rowCitations"):
                print(COMPACT_HELP)
            for source in annotated_sources(packet):
                print(f"[{source['citation']}] {source['text']}", end="")
    finally:
        server.close()


if __name__ == "__main__":
    main()
