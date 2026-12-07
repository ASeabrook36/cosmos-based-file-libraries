"""Serve the complete-set comparison reader over stdio or inspect one local query."""

import argparse
from pathlib import Path

from .native_table_citations_groups import NativeComparisonServer, group_text
from .row_header_citations_mcp import annotated_sources
from .section_mcp import serve


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--originals", required=True, type=Path)
    p.add_argument("--library-id")
    p.add_argument("--search")
    p.add_argument("--individual-only", action="store_true")
    opt = p.parse_args()
    reader = NativeComparisonServer(
        opt.corpus, opt.originals, library_id=opt.library_id, group_labels=not opt.individual_only
    )
    try:
        if opt.search is None:
            serve(reader)
        else:
            packet = reader.call("search_passages", {"query": opt.search})
            for s in annotated_sources(packet):
                print(f"[{s['citation']}] {s['text']}", end="")
            if "completeGroup" in packet:
                print(group_text(packet["completeGroup"]))
    finally:
        reader.close()


if __name__ == "__main__":
    main()
