"""Decide a file's retrieval representation once from its original nonempty block token lengths."""

from statistics import median

from demo.library_transfer.reader.engine import tokens

TARGET = 190


def route(blocks):
    lengths = [tokens(s) for s in blocks if s.strip()]
    if not lengths:
        return "flat190", None
    typical = median(lengths)
    if typical < TARGET / 4:
        return "flat190", typical
    if typical > 2 * TARGET:
        return "near190", typical
    return "paragraph", typical
