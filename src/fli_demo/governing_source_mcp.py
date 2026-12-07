"""Search local documents with an optional original-source join to governing editions."""

import argparse
from pathlib import Path

from .governing_context import GoverningContext
from .nearby_control_mcp import ProximityLibrary
from .section_mcp import DEFAULT_CORPUS, Server, serve
from .source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary


def library(corpus, arm):
    if arm == "nearby":
        return ProximityLibrary(corpus)
    if arm == "governing_context":
        result = ContextLibrary(corpus, "context")
        result.context = GoverningContext(result.context)
        return result
    return ContextLibrary(corpus, arm)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--arm", choices=("passages", "plain", "nearby", "context", "governing_context"), required=True)
    args = parser.parse_args()
    rpc = Server(library(args.corpus, args.arm))
    _, properties, required = rpc.tools["search_passages"]
    rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, properties, required)}
    serve(rpc)


if __name__ == "__main__":
    main()
