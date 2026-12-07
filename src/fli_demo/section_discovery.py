"""Local, source-pinned section discovery over the application's Markdown tree.

The FTS tables model two searchable record kinds. Source reads always resolve against
the immutable UTF-8 snapshot. Discovery descriptions never enter the passage index.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from fli.structure_lab import markdown_document

ARMS = ("passages", "headings", "descriptions")
HITS = 3
PASSAGE_CHARS = 1250
READ_CHARS = 6000
QUERY_CHARS = 1024
DESCRIPTION_CHARS = 640
METADATA_BYTES = 4096
# Ranking uses words rather than treating natural-language questions as FTS expressions.
STOP = frozenset(
    "a an and are as at be by can do does for from how i in is it of on or that the to what when which with".split()
)


@dataclass(frozen=True)
class SourceDocument:
    name: str
    sha256: str
    lines: tuple[str, ...]

    def read(self, start: int, end: int) -> str:
        return "".join(self.lines[start - 1 : end])


@dataclass(frozen=True)
class Section:
    document: SourceDocument
    node: str
    path: tuple[str, ...]
    start: int
    end: int

    @property
    def reference(self) -> str:
        return f"{self.document.name}@{self.document.sha256}#{self.node}"

    def location(self, start: int, end: int) -> dict:
        return {
            "document": self.document.name,
            "source_sha256": self.document.sha256,
            "heading_path": list(self.path),
            "reference": self.reference,
            "start_line": start,
            "end_line": end,
        }

    def evidence(self, start: int, end: int) -> dict:
        return {
            **self.location(start, end),
            "citation": f"{self.document.name}:L{start}-L{end}",
            "text": self.document.read(start, end),
        }


def load_sections(corpus: Path) -> list[Section]:
    sections = []
    for file in sorted(corpus.glob("*.md")):
        raw = file.read_bytes()
        text = raw.decode("utf-8")
        tree = markdown_document(file.name, file.name, text)
        doc = SourceDocument(file.name, hashlib.sha256(raw).hexdigest(), tuple(text.splitlines(keepends=True)))
        if any(len(line) > READ_CHARS for line in doc.lines):
            raise ValueError(f"{file.name} has a source line exceeding the complete-line read budget")
        blocks = {b["id"]: b for b in tree["blocks"]}
        starts = {}
        position = 0
        for number, line in enumerate(doc.lines, 1):
            starts[position] = number
            position += len(line)
        starts[position] = len(doc.lines) + 1
        paths = {}
        for node in tree["nodes"]:
            path = (*paths.get(node["parentId"], ()), node["title"])
            paths[node["id"]] = path
            for block_id in node["blockIds"]:
                b = blocks[block_id]
                # markdown_document partitions each node's own source into exactly one block.
                start, end = starts[b["start"]], starts[b["end"]] - 1
                if doc.read(start, end) != b["text"]:
                    raise ValueError("source coordinates disagree with the Markdown adapter")
                sections.append(Section(doc, node["id"], path, start, end))
    if not sections:
        raise ValueError(f"no Markdown sources found in {corpus}")
    return sections


def inventory(sections: list[Section]) -> list[dict]:
    documents = {}
    for s in sections:
        doc = documents.setdefault(
            s.document.name, {"document": s.document.name, "source_sha256": s.document.sha256, "sections": []}
        )
        doc["sections"].append(
            {
                "id": s.node,
                "heading_path": list(s.path),
                "start_line": s.start,
                "end_line": s.end,
                "text": s.document.read(s.start, s.end),
            }
        )
    return list(documents.values())


def load_descriptions(path: Path, sections: list[Section]) -> dict[str, str]:
    expected: dict[str, dict] = {}
    for s in sections:
        expected.setdefault(s.document.name, {})[s.node] = s
    payload = json.loads(path.read_text(encoding="utf-8"))
    documents = payload.get("documents") if isinstance(payload, dict) else None
    if not isinstance(documents, dict) or documents.keys() != expected.keys():
        raise ValueError("description set must cover exactly the selected documents")
    result = {}
    for filename, nodes in expected.items():
        item = documents[filename]
        if not isinstance(item, dict) or not {"source_sha256", "sections"} <= item.keys():
            raise ValueError(f"invalid discovery record for {filename}")
        if item["source_sha256"] != next(iter(nodes.values())).document.sha256:
            raise ValueError(f"descriptions are stale for {filename}")
        descriptions = item["sections"]
        if not isinstance(descriptions, dict) or descriptions.keys() != nodes.keys():
            raise ValueError(f"description set must cover exactly the sections of {filename}")
        for node, summary in descriptions.items():
            if not isinstance(summary, str) or not summary.strip() or len(summary) > DESCRIPTION_CHARS:
                raise ValueError(f"invalid discovery description for {filename}#{node}")
            result[nodes[node].reference] = summary
    return result


def page_end(section: Section, start: int, budget: int) -> int:
    count = 0
    for line in range(start, section.end + 1):
        count += len(section.document.lines[line - 1])
        if count > budget and line > start:
            return line - 1
    return section.end


def passages(section: Section):
    start = section.start
    while start <= section.end:
        end = page_end(section, start, PASSAGE_CHARS)
        # When possible, keep paragraphs intact at a window boundary.
        if end < section.end:
            for index in range(end, start, -1):
                if not section.document.lines[index - 1].strip() and section.document.read(start, index).strip():
                    end = index
                    break
        if section.document.read(start, end).strip():
            yield start, end
        start = end + 1


class Library:
    def __init__(self, corpus: Path, arm: str, descriptions: Path | None = None):
        if arm not in ARMS:
            raise ValueError("unknown arm")
        self.arm = arm
        sections = load_sections(corpus)
        self.sections = {s.reference: s for s in sections}
        self.descriptions = {}
        if arm == "descriptions":
            if descriptions is None:
                raise ValueError("description search requires a frozen description file")
            self.descriptions = load_descriptions(descriptions, sections)
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE passage_index USING fts5(path, body, tokenize='porter unicode61')")
        self.db.execute("CREATE VIRTUAL TABLE section_index USING fts5(path, body, tokenize='porter unicode61')")
        self.passage_rows, self.section_rows = {}, {}
        for s in sections:
            path = " / ".join(s.path)
            summary = self.descriptions.get(s.reference, "")
            # Keep a full authored heading path or refuse the index. Shortening a path
            # can silently make sources with the same leaf heading look identical.
            metadata = {
                **s.location(s.start, s.end),
                "citation": f"{s.document.name}:L{s.end}-L{s.end}",
                "description": summary,
            }
            if len(json.dumps(metadata, ensure_ascii=False).encode()) > METADATA_BYTES:
                raise ValueError(f"section metadata is too large in {s.document.name}")
            row = self.db.execute("INSERT INTO section_index(path, body) VALUES(?,?)", (path, summary)).lastrowid
            self.section_rows[row] = s
            for start, end in passages(s):
                row = self.db.execute(
                    "INSERT INTO passage_index(path, body) VALUES(?,?)", (path, s.document.read(start, end))
                ).lastrowid
                self.passage_rows[row] = (s, start, end)
        self.db.commit()

    def search(self, query: str, *, sections: bool = False) -> dict:
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError(f"query must be between 1 and {QUERY_CHARS} characters")
        if sections and self.arm == "passages":
            raise ValueError("section discovery is unavailable in this condition")
        terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))
        terms = [t for t in terms if t not in STOP] or terms
        expr = " OR ".join(f'"{t}"' for t in terms[:64])
        table = "section_index" if sections else "passage_index"
        # Fixed table names; supply the FTS expression and row limit as bound parameters.
        sql = f"SELECT rowid FROM {table} WHERE {table} MATCH ? ORDER BY bm25({table}), rowid LIMIT ?"
        rows = [r[0] for r in self.db.execute(sql, (expr, HITS))] if expr else []
        if sections:
            cards = []
            for row in rows:
                s = self.section_rows[row]
                card = s.location(s.start, s.end)
                if self.descriptions:
                    card["description"] = self.descriptions[s.reference]
                cards.append(card)
            return {"kind": "discovery_hints", "sections": cards}
        sources = [s.evidence(start, end) for s, start, end in (self.passage_rows[r] for r in rows)]
        return {"kind": "source_passages", "sources": sources}

    def read(self, reference: str, start_line: int | None = None) -> dict:
        if not isinstance(reference, str) or reference not in self.sections:
            raise ValueError("unknown or stale section reference")
        section = self.sections[reference]
        start = section.start if start_line is None else start_line
        if type(start) is not int or not section.start <= start <= section.end:
            raise ValueError("starting line is outside the referenced section")
        end = page_end(section, start, READ_CHARS)
        return {
            "kind": "original_source",
            "section_start_line": section.start,
            "section_end_line": section.end,
            "complete_section": start == section.start and end == section.end,
            "next_start_line": end + 1 if end < section.end else None,
            "sources": [section.evidence(start, end)],
        }
