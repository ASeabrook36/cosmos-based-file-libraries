"""Automatically attach a small complete set of original rows for an explicit printed field/value query."""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from pathlib import Path

from .file_library_mcp import covered
from .indexed_library_mcp import grouped
from .section_mcp import encoded, serve
from .table_evidence_lookup_mcp import TableEvidenceServer

MAX_ROWS = 3
MAX_ADDITION_BYTES = 3500
NEGATIVE_OR_ALTERNATIVE = re.compile(
    r"\b(?:not|except|exclude\w*|excluding|without|other than|instead of|different from|versus|vs|or|between)\b", re.I
)
BIND = re.compile(r"\s*(?:(?:equals?|is|of|named|called|numbered)\s+)?(?:[=:＃#]\s*)?", re.I)
QUOTED = re.compile(r"""(?:"([^"\n]*)"|'([^'\n]*)'|`([^`\n]*)`|“([^”\n]*)”)""")
FOLLOW = re.compile(
    r"^(?:\s*$|\s*(?:,(?!\d)|[;?!:)\]])|\.(?:\s|$)|\s+(?:and|in|on|from|for|at|with|under|by|what|which|whose|who|"
    r"where|when|does|did|is|are|was|were|has|have|as|per|record|row|entry)\b)",
    re.I,
)


def field_pattern(field):
    pieces = re.split(r"[\s_-]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", field))
    return r"(?<!\w)" + r"[\s_-]+".join(map(re.escape, pieces)) + r"(?!\w)"


class AutoTableEvidenceServer(TableEvidenceServer):
    def __init__(self, corpus, max_calls=None, *, library_id=None):
        super().__init__(corpus, max_calls, library_id=library_id)
        del self.tools["lookup_table_rows"]
        markers = defaultdict(set)
        for names in self.table_fields.values():
            for name in names.values():
                if 0 < len(name) <= 160:
                    markers[field_pattern(name).casefold()].add(name.casefold())
        self.field_markers = [(re.compile(p, re.I), fields) for p, fields in sorted(markers.items())]

    def call(self, name, args):
        if name == "lookup_table_rows":
            raise ValueError("Unknown tool for this library")
        return super().call(name, args)

    def literal(self, field, after):
        rest = after[BIND.match(after).end() :]
        if quoted := QUOTED.match(rest):
            value = next(v for v in quoted.groups() if v is not None)
            return value if 0 < len(value) <= 256 and (field, value) in self.postings else None
        # Match the longest complete printed value at this location without normalizing case, digits or units.
        # Constrain work to the public lookup's maximum literal length.
        for end in range(min(len(rest), 256), 0, -1):
            if not rest[end - 1].isspace() and FOLLOW.match(rest[end:]) and (field, rest[:end]) in self.postings:
                return rest[:end]
        return None

    def select(self, query):
        if NEGATIVE_OR_ALTERNATIVE.search(query):
            return []
        # A filename scopes lookup only when copied literally. Never guess an unknown file or pick between two.
        documents = {d for d in self.doc_keys if re.search(r"(?<![\w.-])" + re.escape(d) + r"(?![\w.-])", query)}
        filename_count = len(re.findall(r"\.md\b", query, flags=re.I))
        if len(documents) > 1 or (filename_count and not documents):
            return []
        if documents and re.search(r"\.md\b", query.replace(next(iter(documents)), ""), re.I):
            return []
        fields = {}
        spans = []
        for pattern, names in self.field_markers:
            for marker in pattern.finditer(query):
                for field in names:
                    after = query[marker.end() :]
                    val = self.literal(field, after)
                    if val is None and re.match(r"""\s*(?:[=:#"'`“]|equals?\s)""", after, re.I):
                        return []
                    if val is not None:
                        spans.append((marker.start(), marker.end(), field, val))
        # Prefer the full header when a shorter field name is nested in it.
        spans = [s for s in spans if not any(t[0] <= s[0] and t[1] >= s[1] and t[:2] != s[:2] for t in spans)]
        for start, end, field, value in spans:
            if field in fields and fields[field] != value:
                return []
            if any(s[:2] == (start, end) and s[2] != field for s in spans):
                return []
            fields[field] = value
        if not 1 <= len(fields) <= 4:
            return []
        # A bare second value after 'and' may be another selector for the same field.
        for conjunction in re.finditer(r"(?:\band\s+|,\s+)", query, re.I):
            tail = query[conjunction.end() :]
            if any(self.literal(f, tail) is not None for f in fields):
                return []
        hits = set.intersection(*(self.postings[pair] for pair in fields.items()))
        keys = sorted(k for k in hits if not documents or k[0] in documents)
        if not 1 <= len(keys) <= MAX_ROWS or len({self.local.tables[k].key for k in keys}) != 1:
            return []
        return keys

    def _local_context(self, query):
        packet = super()._local_context(query)
        keys = self.select(query)
        if not keys:
            return packet
        present = covered(packet["sources"])
        head = self.local.tables[keys[0]].key
        missing = {head, *keys} - present
        if not missing:
            return packet
        extra = grouped(self.owners, missing)
        doc = head[0]
        # Budget for the new serialized public source records and labels before issuing any session aliases.
        upper_bound = {"sources": extra, "rowCitations": {doc: {str(k[1]): "R999999999999" for k in keys}}}
        if len(encoded(upper_bound).encode()) > MAX_ADDITION_BYTES:
            return packet
        labels = {d: dict(v) for d, v in packet.get("rowCitations", {}).items()}
        for _, row in keys:
            labels.setdefault(doc, {})[str(row)] = self.citation_aliases.issue(self.target(doc, row))
        return {**packet, "sources": [*packet["sources"], *extra], "rowCitations": labels}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--library-id")
    args = cli.parse_args()
    serve(AutoTableEvidenceServer(args.corpus, library_id=args.library_id))


if __name__ == "__main__":
    main()
