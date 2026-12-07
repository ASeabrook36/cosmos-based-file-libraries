"""Recognize exact issued cell IDs in ordinary prose and citation groups."""

import re
from typing import NamedTuple

from .cited_worksheet_dates_mcp import CitedWorksheetDatesServer

CORE = re.compile(r"cell-[0-9a-f]{16}")
PAIRS = {"[": "]", "(": ")", "{": "}", "【": "】", "［": "］", "（": "）", "〔": "〕"}
QUOTES = {"`": "`", '"': '"', "'": "'", "‘": "’", "“": "”"}
SEPARATORS = ",;，；、"
LINE_REF = re.compile(r"(?:[\w.%+-]+\.md:)?L[1-9]\d*(?:[-–]L?[1-9]\d*)?")


class CellCitationMatch(NamedTuple):
    start: int
    end: int
    canonical: str


def paired_positions(text):
    stack = []
    positions = set()
    for i, char in enumerate(text):
        if char in PAIRS:
            stack.append((i, PAIRS[char]))
        elif char in PAIRS.values() and stack:
            left, expected = stack.pop()
            if char == expected:
                positions.update((left, i))
            else:
                stack.clear()
    return positions


def issued_cell_spans(text, issued):
    """Yield exact supplied ID cores. Offsets exclude brackets, punctuation and other references."""
    paired = paired_positions(text)
    for m in CORE.finditer(text):
        a, b = m.span()
        before = text[a - 1] if a else " "
        after = text[b] if b < len(text) else " "
        if not (before.isspace() or a - 1 in paired or before in SEPARATORS or before in QUOTES or before in ":："):
            continue
        prose_stop = after in ".!?。！？" and (
            b + 1 == len(text) or text[b + 1].isspace() or b + 1 in paired or text[b + 1] in QUOTES.values()
        )
        if not (after.isspace() or b in paired or after in SEPARATORS or after in QUOTES.values() or prose_stop):
            continue
        canonical = "[" + m[0] + "]"
        if canonical in issued:
            yield CellCitationMatch(a, b, canonical)


def unwrap(value):
    pairs = {**PAIRS, **QUOTES}
    while len(value) > 1 and pairs.get(value[0]) == value[-1]:
        value = value[1:-1].strip()
    return value


def one_cell_citation(value, issued):
    """Read one ID, optionally grouped with printed line references. Ambiguous groups fail closed."""
    if not isinstance(value, str):
        raise ValueError("Supply one issued cell citation")
    value = value.strip()
    contents = unwrap(value)
    parts = [unwrap(s.strip()) for s in re.split(f"[{SEPARATORS}]", contents)]
    if len(parts) > 1 and contents == value:
        raise ValueError("Enclose a group of references in citation brackets")
    ids = []
    for part in parts:
        if CORE.fullmatch(part):
            ids.append("[" + part + "]")
        elif not LINE_REF.fullmatch(part):
            raise ValueError("Unknown or malformed cell citation")
    if len(ids) != 1 or ids[0] not in issued:
        raise ValueError("Expected exactly one cell citation issued in this session")
    return ids[0]


def open_cell_citation(server, locator):
    return server.call("resolve_cell_citation", {"citation": one_cell_citation(locator, server.issued)})


class FolderCellCitationServer(CitedWorksheetDatesServer):
    """The sealed date reader with a punctuation-tolerant lookup for local clients."""

    def call(self, name, args):
        if name == "resolve_cell_citation" and isinstance(args, dict) and set(args) == {"citation"}:
            args = {"citation": one_cell_citation(args["citation"], self.issued)}
        return super().call(name, args)
