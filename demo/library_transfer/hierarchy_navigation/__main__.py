"""Inspect headings and equal-cost ordinary windows in one local UTF-8 text file."""

import argparse
import hashlib
from contextlib import closing
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder

from . import qualified, reader
from .ranges import Originals


def inspect(path, question, interface, selected, encoder):
    data = path.read_bytes()
    text = data.decode("utf-8")
    if not text.strip() or not question.strip():
        raise ValueError("Choose a nonempty original file and question")
    digest = hashlib.sha256(data).hexdigest()
    with closing(qualified.File(path.name, text, digest, encoder)) as index:
        result = index.offers(question, encoder.encode([question], cache=False)[0])[interface]
    openings = result["opening"]
    original = Originals(path.parent, {path.name: digest})
    remaining = reader.CAP - openings["tokens"]
    read = []
    if len(selected) > 2 or len(set(selected)) != len(selected):
        raise ValueError("Choose up to two distinct displayed options")
    for option in selected:
        if option not in result["options"]:
            raise ValueError(f"Unknown option {option}")
        item = result["options"][option]
        if item["cost"] > remaining:
            raise ValueError(f"{option} costs {item['cost']} tokens and {remaining} remain")
        src = item["view"]["sources"][0]
        verified = original.view(path.name, src["absolute_start"], src["absolute_end"])
        if verified != item["view"]:
            raise ValueError("The original source changed since indexing")
        read.append((option, verified))
        remaining -= verified["tokens"]
    return openings, result["menu"], read, remaining


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--interface", choices=reader.ARMS, default="headings")
    parser.add_argument("--open", nargs="*", default=[], metavar="OPTION")
    parser.add_argument("--cache", type=Path, help="Optional persistent SQLite cache for original passage vectors")
    args = parser.parse_args()
    try:
        with DenseEncoder(args.cache) as encoder:
            opening, menu, reads, remaining = inspect(args.file, args.question, args.interface, args.open, encoder)
    except (OSError, UnicodeError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Opening · {opening['tokens']} source tokens\n\n{opening['text']}\n\n{menu}")
    for option, view in reads:
        print(f"\nOpened {option} · {view['tokens']} source tokens\n\n{view['text']}")
    print(f"\n{remaining} source tokens remaining")


if __name__ == "__main__":
    main()
