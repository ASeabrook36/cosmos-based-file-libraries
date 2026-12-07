import argparse
from pathlib import Path

from fli_demo.governing_passages import PassageServer
from fli_demo.section_mcp import serve

from . import GoverningLibrary


def main():
    parser = argparse.ArgumentParser(
        description="Open governing or equally sized neighboring sources in a Markdown library"
    )
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--arm", choices=["nearby", "governing"], default="governing")
    parser.add_argument("--query", help="Print a source card. Omit to start the stdio MCP server.")
    args = parser.parse_args()
    lib = GoverningLibrary(args.corpus)
    try:
        if args.query:
            print(lib.pair(args.query)[args.arm]["text"])
        else:
            serve(PassageServer(lib, args.arm))
    finally:
        lib.close()


if __name__ == "__main__":
    main()
