"""Expose matched literal, locally labeled, or full file-library interfaces for the mixed-library comparison."""

import argparse
from pathlib import Path

from .file_library_mcp import FileLibraryServer
from .section_mcp import serve


class ComparisonServer(FileLibraryServer):
    def __init__(self, corpus, mode, max_calls=None):
        if mode not in ("passages", "labels", "library"):
            raise ValueError("Unknown mixed-library comparison mode")
        self.literal = mode == "passages"
        super().__init__(corpus, "library" if mode == "library" else "search", max_calls)

    def _local_context(self, query):
        return self.library.search(query) if self.literal else super()._local_context(query)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", required=True, type=Path)
    p.add_argument("--mode", required=True, choices=["passages", "labels", "library"])
    p.add_argument("--max-calls", type=int)
    a = p.parse_args()
    serve(ComparisonServer(a.corpus, a.mode, a.max_calls))


if __name__ == "__main__":
    main()
