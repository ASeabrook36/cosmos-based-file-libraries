"""Inspect the frozen navigation reader on a selected Markdown or plain-text source, using the local encoder."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from navigation import ARMS, NavigationFile  # noqa: E402

from demo.library_transfer.reader import DenseEncoder  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original UTF-8 Markdown or text file")
    parser.add_argument("question", help="Search within the selected source")
    parser.add_argument("--view", choices=ARMS, default="sections")
    parser.add_argument(
        "--open", nargs="+", default=[], metavar="ID", help="Open up to three IDs from this question's menu"
    )
    parser.add_argument("--cache", type=Path, help="Optional path for reusable local embeddings")
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_file() or not args.question.strip():
        parser.error("Provide a readable source file and a nonempty search question.")
    with DenseEncoder(args.cache) as encoder:
        file = NavigationFile(source.parent, source.name, encoder)
        try:
            shown = file.offer(args.question)[args.view]
            print(shown["text"])
            if args.open:
                try:
                    read = file.open(args.open, args.view, set(shown["ids"]))
                except ValueError as error:
                    parser.error(str(error))
                print("\nOpened evidence\n" + read["text"])
        finally:
            file.close()


if __name__ == "__main__":
    main()
