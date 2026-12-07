"""Conservative original-heading recognition for unstructured source extracts."""

import re

from . import reader

TRAILING = {"a", "an", "and", "at", "by", "for", "from", "in", "into", "of", "on", "or", "that", "the", "to", "with"}
SPACED = re.compile(r"^(?:[A-Za-z]\s+){3,}[A-Za-z]\.?$")
EXPLICIT_NAME = re.compile(
    r"^(book|part|chapter|title|article|section|appendix|item)\s+(\d+(?:\.\d+)*[A-Z]?|[ivxlcdm]+|[A-Z])\b(.*)$", re.I
)
NUMERIC = re.compile(r"^(\d+(?:\.\d+)*[.)]?)\s+(\S.*)$")


def permitted(head):
    s = head.title.strip()
    if s.startswith("#") or reader.LATEX.match(s):
        return True
    if SPACED.fullmatch(s) or s.endswith((",", ";")):
        return False
    words = re.findall(r"[A-Za-z']+", s)
    if not words or words[-1].lower() in TRAILING:
        return False
    if match := EXPLICIT_NAME.match(s):
        after = match[3].strip()
        if after.startswith((",", ")", ";")):
            return False
        after = after.lstrip(" .:–—-")
        return not after or not after[0].islower()
    if match := NUMERIC.match(s):
        rest = match[2]
        return (
            not rest[0].islower()
            and not re.search(r"[,;]", s)
            and not re.search(r"\b(?:we|they|it|these|is|are|was|were|will|should|must|could)\b", rest, re.I)
        )
    return True


class File(reader.File):
    def __init__(self, name, text, digest, encoder):
        super().__init__(name, text, digest, encoder)
        self.heads = [h for h in self.heads if permitted(h)]
        self.points = [h.at for h in self.heads]
