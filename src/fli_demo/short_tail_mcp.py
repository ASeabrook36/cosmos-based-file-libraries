"""Optionally finish the last one or two unseen original lines in a short, already-read authored section."""

import argparse
import re
from pathlib import Path

from .file_library_mcp import FileLibraryServer, covered
from .section_mcp import serve

MODES = ("adaptive", "short_tail")
MAX_SECTION_LINES = 48
MAX_SECTION_BYTES = 5000
MAX_TAIL_BYTES = 600
MARKUP = re.compile(r"^\s*(?:#{1,6}(?:\s|$)|\|[|:\s-]+\|\s*$)")


def original_suffix(section, seen):
    if section.end - section.start + 1 > MAX_SECTION_LINES or len(section.path) < 2:
        return None
    doc = section.document
    if len(doc.read(section.start, section.end).encode()) > MAX_SECTION_BYTES:
        return None
    nonblank = [n for n in range(section.start, section.end + 1) if doc.lines[n - 1].strip()]
    missing = [n for n in nonblank if (doc.name, n) not in seen]
    if len(missing) not in (1, 2) or missing != nonblank[-len(missing) :]:
        return None
    if not any(not MARKUP.match(doc.lines[n - 1]) for n in nonblank[: -len(missing)]):
        return None
    if not any(not MARKUP.match(doc.lines[n - 1]) for n in missing):
        return None
    first, last = missing[0], missing[-1]
    if len(doc.read(first, last).encode()) > MAX_TAIL_BYTES:
        return None
    return section.evidence(first, last)


class ShortTailServer(FileLibraryServer):
    def __init__(self, corpus, mode="short_tail", max_calls=None):
        if mode not in MODES:
            raise ValueError("Choose adaptive or short_tail")
        super().__init__(corpus, "adaptive", max_calls)
        self.finish = mode == "short_tail"

    def _local_context(self, query):
        packet = super()._local_context(query)
        if self.finish:
            seen = covered([row for row, _ in self.history.values()] + packet["sources"])
            ranked = self.library.search(query)["sources"]
            assert packet["sources"][: len(ranked)] == ranked
            for reference in dict.fromkeys(row["reference"] for row in ranked):
                suffix = original_suffix(self.library.sections[reference], seen)
                if suffix is not None:
                    packet["sources"].append(suffix)
                    break
        return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--mode", choices=MODES, default="short_tail")
    p.add_argument("--max-calls", type=int)
    a = p.parse_args()
    serve(ShortTailServer(a.corpus, a.mode, a.max_calls))


if __name__ == "__main__":
    main()
