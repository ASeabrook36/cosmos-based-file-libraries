"""Start the local file-library MCP server with scoped reference following."""

import argparse
import sys
from contextlib import closing
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from demo.reference_follow.compat import Library
from demo.reference_follow.reader import ARMS
from demo.reference_follow.server import ReferenceServer
from fli_demo.section_mcp import serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--arm", choices=ARMS, default="follow")
    args = parser.parse_args()
    with closing(Library(args.corpus)) as lib:
        serve(ReferenceServer(lib, args.arm))


if __name__ == "__main__":
    main()
