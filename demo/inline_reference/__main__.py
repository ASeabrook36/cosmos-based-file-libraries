"""Start the local MCP server with either on-demand or inline directory references."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from demo.inline_reference.reader import ARMS, Library
from demo.reference_follow.server import ReferenceServer
from fli_demo.section_mcp import serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--arm", choices=ARMS, default="inline")
    args = parser.parse_args()
    with closing(Library(args.corpus)) as lib:
        server = ReferenceServer(lib, "follow")
        server.session = lib.session(args.arm)
        serve(server)


if __name__ == "__main__":
    main()
