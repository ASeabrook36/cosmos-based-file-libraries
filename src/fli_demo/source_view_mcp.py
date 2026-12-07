"""Serve the source-context reader with a compact, reversible MCP presentation."""

import argparse
from pathlib import Path

from .section_mcp import DEFAULT_CORPUS, serve
from .source_context_mcp import ARMS, server
from .source_view import CompactServer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=ARMS, default="context")
    args = parser.parse_args()
    ordinary = server(args.corpus, args.arm)
    rpc = CompactServer(ordinary.library)
    rpc.tools = ordinary.tools
    serve(rpc)


if __name__ == "__main__":
    main()
