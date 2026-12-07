"""Compile one revision's evidence coordinates. Original text has exactly one canonical byte stream."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from itertools import groupby

from fli.structural_enrichment import markdown_structure

from .section_discovery import READ_CHARS, Section, SourceDocument, passages
from .section_links_mcp import MD_LINK
from .source_context import GENERIC, IDENTITY_HEADER, STATUS_WORDS, SourceContext, table_cells, words

FORMAT = "context-md-lines-v1"


def packed(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def runs(numbers):
    """Inclusive ranges from sorted, unique original line numbers."""
    for _, group in groupby(enumerate(numbers), lambda pair: pair[1] - pair[0]):
        block = [n for _, n in group]
        yield (block[0], block[-1])


@dataclass
class Prepared:
    source: SourceDocument
    sections: dict[str, Section]
    artifact: dict
    authority: list
    heading_terms: set[str]
    volumes: list

    @classmethod
    def build(cls, data: bytes, document_id: str, file_name: str):
        if not file_name.casefold().endswith(".md"):
            raise ValueError("The local projection accepts UTF-8 Markdown files")
        text = data.decode("utf-8")
        source = SourceDocument(document_id, sha(data), tuple(text.splitlines(keepends=True)))
        if any(len(line) > READ_CHARS for line in source.lines):
            raise ValueError("Original line exceeds the complete-line read budget")
        blocks, tree = markdown_structure(data, document_id, file_name)
        offsets = {}
        offset = 0
        for n, line in enumerate(text.removeprefix("\ufeff").splitlines(keepends=True), 1):
            offsets[offset] = n
            offset += len(line)
        offsets[offset] = len(source.lines) + 1
        nodes = {n["id"]: n for n in tree["nodes"]}
        paths = {}
        for node in tree["nodes"]:
            paths[node["id"]] = (*paths.get(node["parentId"], ()), node["title"])
        sections = {}
        layout = []
        volumes = []
        for block in blocks:
            loc = block.location
            node = loc["nodeId"]
            start, end = offsets[loc["charStart"]], offsets[loc["charEnd"]] - 1
            section = Section(source, node, paths[node], start, end)
            raw_block = source.read(start, end)
            if (raw_block.removeprefix("\ufeff") if start == 1 else raw_block) != block.text:
                raise ValueError("Canonical Markdown bytes differ from declared source coordinates")
            sections[node] = section
            layout.append([node, nodes[node]["parentId"], nodes[node]["title"], start, end])
            volumes.extend((section, lo, hi) for lo, hi in passages(section))
        if not sections:
            raise ValueError("No source sections")
        index = SourceContext(sections.values())
        tables = {}
        for (_, row), header in index.tables.items():
            key = header.section.node, header.number
            tables.setdefault(key, []).append(row)
        authority = []
        for rule in index.rules:
            column = None
            if rule.header:
                column = next(
                    (i for i, cell in enumerate(table_cells(rule.header.text)) if IDENTITY_HEADER.search(cell)), 0
                )
            authority.append(
                {
                    "node": rule.line.section.node,
                    "line": rule.line.number,
                    "header": rule.header.number if rule.header else None,
                    "identityColumn": column,
                    "subject": list(rule.subject),
                    "codes": sorted(rule.labels),
                    "links": sorted(rule.links),
                    "subjectLinks": [m[1] for m in MD_LINK.finditer(table_cells(rule.line.text)[column])]
                    if column is not None
                    else [],
                    "bounds": list(rule.bounds),
                }
            )
        artifact = {
            "format": FORMAT,
            "nodes": layout,
            "tables": [[node, header, min(rows), max(rows)] for (node, header), rows in tables.items()],
            "fences": list(runs(sorted(n for _, n in index.fenced))),
        }
        return cls(source, sections, artifact, authority, set(index.term_documents), volumes)


def lookup_terms(row):
    # A phrase, subset or qualifier match requires *all* distinguishing words.
    # Store one mandatory anchor per possible spelling, plus each explicit code.
    # Choosing a mixed alphanumeric token avoids fanning out on its numeric suffix.
    labels = set(row["codes"])
    useful = set(row["subject"]) - GENERIC - STATUS_WORDS
    named = useful - {token for label in labels for token in words(label)}

    def anchor(tokens):
        return max(
            tokens,
            key=lambda t: (
                any(ch.isdigit() for ch in t) and any(ch.isalpha() for ch in t),
                any(ch.isalpha() for ch in t),
                len(t),
                t,
            ),
        )

    if useful:
        labels.add(anchor(useful))
    if row["codes"] and len(named) >= 2:
        labels.add(anchor(named))
    return labels
