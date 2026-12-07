"""Replay frozen retrieval and packaging on the two separately reserved whole libraries."""

import argparse
from unittest.mock import patch

from demo.library_transfer.claim_evidence import heading_only, search, select
from demo.library_transfer.eval import study

BASE = study.root_for("heading-confirm")
OUT = study.root_for("heading-confirm-packets")


def run(panel):
    cache = select.DATA / "heading-confirm-cache"
    cache.mkdir(exist_ok=True)
    with patch.object(select, "OUT", BASE), patch.object(select, "DATA", cache):
        search.run(panel)
    heading_only.run(BASE, OUT, panel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("A", "B"))
    run(parser.parse_args().panel)
