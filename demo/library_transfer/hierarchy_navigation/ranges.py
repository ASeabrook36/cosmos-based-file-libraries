"""Reconstitute a citable interval from the exact original revision without loading a search model."""

import bisect
import hashlib
from pathlib import Path

from demo.library_transfer.reader.engine import tokens


class Originals:
    def __init__(self, corpus, expected):
        self.corpus = Path(corpus)
        self.expected = expected
        self.loaded = {}

    def view(self, doc, lo, hi):
        if doc not in self.expected:
            raise ValueError("Unknown bound source")
        if doc not in self.loaded:
            data = (self.corpus / doc).read_bytes()
            checksum = hashlib.sha256(data).hexdigest()
            if checksum != self.expected[doc]:
                raise ValueError("Source revision changed")
            text = data.decode()
            starts = []
            n = 0
            for line in text.splitlines(keepends=True):
                starts.append(n)
                n += len(line)
            self.loaded[doc] = (text, starts)
        full, starts = self.loaded[doc]
        if not 0 <= lo < hi <= len(full):
            raise ValueError("Invalid original source location")
        first = bisect.bisect_right(starts, lo)
        last = bisect.bisect_right(starts, hi - 1)
        fragment = full[lo:hi]
        text = f"[{doc}:L{first}-L{last}]\n" + fragment
        return {
            "text": text,
            "tokens": tokens(text),
            "sources": [
                {
                    "document": doc,
                    "start_line": first,
                    "end_line": last,
                    "absolute_start": lo,
                    "absolute_end": hi,
                    "source_sha256": self.expected[doc],
                    "text": fragment,
                }
            ],
        }
