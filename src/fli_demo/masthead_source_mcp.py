"""Search passages with source-bound mastheads for documents with the same printed title."""

import argparse
from pathlib import Path

from .governing_source_mcp import library as governing_library
from .masthead_context import MastheadContext
from .section_mcp import DEFAULT_CORPUS, Server, serve
from .source_context_mcp import SEARCH_DESCRIPTION, ContextLibrary


def library(corpus, arm):
    if arm in {"masthead_context", "first_lines"}:
        result = ContextLibrary(corpus, "context")
        result.context = MastheadContext(result.context, simple=arm == "first_lines")
        return result
    return governing_library(corpus, arm)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    p.add_argument(
        "--arm",
        choices=("plain", "context", "nearby", "governing_context", "first_lines", "masthead_context"),
        required=True,
    )
    a = p.parse_args()
    rpc = Server(library(a.corpus, a.arm))
    _, properties, required = rpc.tools["search_passages"]
    rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, properties, required)}
    serve(rpc)


if __name__ == "__main__":
    main()
