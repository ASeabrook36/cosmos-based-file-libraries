"""Add citable publisher edition declarations to the original ranked sources in a local library."""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from pathlib import Path

from .governing_source_mcp import library as governing_library
from .publisher_metadata import KEYS, declared_edition
from .section_mcp import DEFAULT_CORPUS, Server, encoded, serve
from .source_context import Line
from .source_context_mcp import SEARCH_DESCRIPTION

HISTORICAL = re.compile(
    r"\b(?:edition|version|revision|release|historical|previously|former|before|after|"
    r"as of|in force|which applied|which applies|(?:19|20|21)\d{2})\b",
    re.I,
)


class PublisherContext:
    def __init__(self, previous, sections, fields=KEYS):
        self.previous = previous
        self.by_doc = {}
        groups = defaultdict(list)
        for section in sections:
            groups[section.document.name].append(section)
        for doc, group in groups.items():
            group.sort(key=lambda s: s.start)
            src = group[0].document
            candidate = declared_edition(src.lines, fields)
            if not candidate:
                continue
            owner = next((s for s in group if s.start <= candidate.line <= s.end), None)
            if owner is None:
                continue
            family = next((s.path[-1].casefold() for s in group if len(s.path) == 2), None)
            self.by_doc[doc] = (candidate, Line(owner, candidate.line), family)

    def attachments(self, sources, query, *, governing=True):
        old = self.previous.attachments(sources, query, governing=governing)
        if not governing or not sources:
            return old
        values = defaultdict(set)
        for h in sources:
            record = self.by_doc.get(h["document"])
            if record and record[2]:
                values[record[2]].add(record[0].value.casefold())
        historical = bool(HISTORICAL.search(query))
        covered = {(h["document"], n) for h in sources for n in range(h["start_line"], h["end_line"] + 1)}
        chosen = {}
        for hit in sources:
            record = self.by_doc.get(hit["document"])
            if not record:
                continue
            field, line, family = record
            if historical or (family and len(values[family]) > 1):
                self.previous.local._add(chosen, covered, [line], "publisher_declared_edition", hit["citation"])
        if not chosen:
            return old
        groups = defaultdict(list)
        for line, relation, origin in old.values():
            groups[relation, origin].append(line)
        for (relation, origin), lines in groups.items():
            self.previous.local._add(chosen, covered, lines, relation, origin)
        return chosen


def library(corpus, arm, *, fields=KEYS):
    if arm != "publisher_context":
        return governing_library(corpus, arm)
    lib = governing_library(corpus, "governing_context")
    lib.context = PublisherContext(lib.context, lib.sections.values(), fields)
    return lib


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    p.add_argument("--arm", choices=["plain", "context", "governing_context", "publisher_context"], required=True)
    p.add_argument(
        "--edition-field",
        action="append",
        default=[],
        metavar="NAME",
        help="Additional trusted publisher field spelling for document edition identity",
    )
    p.add_argument("--explain", metavar="QUESTION")
    args = p.parse_args()
    try:
        lib = library(args.corpus, args.arm, fields=KEYS | set(args.edition_field))
        if args.explain is not None:
            packet, why = lib.packet(args.explain)
            print(encoded({"result": packet, "selections": why}))
            return
        rpc = Server(lib)
        _, props, required = rpc.tools["search_passages"]
        rpc.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
        serve(rpc)
    except (OSError, ValueError) as e:
        p.exit(2, f"Cannot open source context: {e}\n")


if __name__ == "__main__":
    main()
