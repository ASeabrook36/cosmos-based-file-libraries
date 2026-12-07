"""Replay the sealed search using JSON-native list types when comparing its saved manifest."""

import argparse
from demo.library_transfer.eval import study
from demo.library_transfer.row_repair import search


def execute(panel):
    lock = study.read(search.OUT / "reader-lock.json")
    assert tuple(lock["methods"]) == search.ARMS and tuple(lock["budgets"]) == search.CAPS
    # write_once compares decoded Python values; JSON arrays always decode as lists.
    search.ARMS, search.CAPS = list(search.ARMS), list(search.CAPS)
    search.run(panel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=["A","B"])
    execute(parser.parse_args().panel)
