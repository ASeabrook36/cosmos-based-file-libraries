"""Local matched reader. Only the rendering of search results varies between arms."""

from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from fli.chunking import TiktokenTokenizer
from fli.structure_lab import markdown_document
from fli_demo.section_discovery import QUERY_CHARS, STOP, SourceDocument

ARMS = ("flat", "structure")
HITS = 3
PASSAGE_TOKENS = 140
READ_TOKENS = 420
OUTLINE_ENTRIES = 32


def tool(name, description, properties, required=()):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
    }


SCOPE = {"type": "string", "description": "A document or section ID from a result. Omit to use the whole library."}
TOOL_SCHEMA = [
    tool(
        "search",
        "Search for up to three original passages in relevance order. Use their original filename and lines to cite.",
        {"query": {"type": "string", "minLength": 1, "maxLength": QUERY_CHARS}, "scope": SCOPE},
        ["query"],
    ),
    tool(
        "outline",
        "List documents in the library, or show a document or section's immediate children with reading sizes. "
        "Outline labels aid navigation. Use search or read to obtain original evidence.",
        {"scope": SCOPE, "cursor": {"type": "integer", "minimum": 0, "description": "Copy next_cursor to continue."}},
    ),
    tool(
        "read",
        "Open the original text of a passage, section (including descendants), or document by ID. "
        "The default page budget is 420 source tokens. Copy next_start_line to continue. Cite the original lines.",
        {
            "id": {"type": "string"},
            "start_line": {"type": "integer", "minimum": 1},
            "max_tokens": {"type": "integer", "minimum": 1, "maximum": READ_TOKENS},
        },
        ["id"],
    ),
]


@dataclass
class Node:
    id: str
    kind: str
    doc: SourceDocument
    start: int
    end: int
    path: tuple[str, ...]
    document_id: str
    section_id: str
    tokens: int = 0

    def trace(self, start, end):
        return {"document": self.doc.name, "source_sha256": self.doc.sha256, "start_line": start, "end_line": end}

    def hit(self):
        return {
            **self.trace(self.start, self.end),
            "document_id": self.document_id,
            "section_id": self.section_id,
            "passage_id": self.id,
        }

    def excerpt(self, start, end):
        return f"{self.doc.name}:L{start}-L{end}\n" + self.doc.read(start, end)


class Library:
    """A process-local immutable edition with one ranking and one set of source spans for both presentations."""

    def __init__(self, corpus):
        self.tokenizer = TiktokenTokenizer()
        self.nodes: dict[str, Node] = {}
        self.children = defaultdict(list)
        self.sections = 0
        self.passages = []
        self.db = sqlite3.connect(":memory:")
        try:
            self.db.execute("CREATE VIRTUAL TABLE passages USING fts5(path,body,tokenize='porter unicode61')")
            for i, file in enumerate(sorted(Path(corpus).glob("*.md")), 1):
                self._add_document(file, f"D{i:02d}")
            if not self.passages:
                raise ValueError("Corpus needs at least one Markdown file with original body text")
            self.db.commit()
        except BaseException:
            self.close()
            raise

    def close(self):
        self.db.close()

    def _size(self, text):
        return len(self.tokenizer.encode(text))

    def _register(self, node, parent):
        self.nodes[node.id] = node
        self.children[parent].append(node.id)
        return node

    def _add_document(self, file, document_id):
        raw = file.read_bytes()
        text = raw.decode("utf-8")
        doc = SourceDocument(file.name, hashlib.sha256(raw).hexdigest(), tuple(text.splitlines(keepends=True)))
        if any(self._size(line) > PASSAGE_TOKENS for line in doc.lines):
            raise ValueError(f"{file.name}: a complete original line exceeds {PASSAGE_TOKENS} tokens")
        tree = markdown_document(file.name, file.name, text)
        boundary = {0: 1}
        offset = 0
        for number, line in enumerate(doc.lines, 1):
            offset += len(line)
            boundary[offset] = number + 1
        blocks = {b["id"]: (boundary[b["start"]], boundary[b["end"]] - 1) for b in tree["blocks"]}

        root = self._register(Node(document_id, "document", doc, 1, len(doc.lines), (), document_id, document_id), None)
        owners = {tree["nodes"][0]["id"]: root}
        for part in tree["nodes"]:
            parent = owners.get(part["parentId"])
            for block in part["blockIds"]:
                start, end = blocks[block]
                owner = root
                if parent:
                    self.sections += 1
                    section_id = f"S{self.sections:03d}"
                    path = (*parent.path, part["title"])
                    owner = self._register(
                        Node(section_id, "section", doc, start, end, path, document_id, section_id), parent.id
                    )
                    owners[part["id"]] = owner
                    start += 1  # The original heading remains available on a section read, in either arm.
                self._add_passages(owner, start, end)
        for part in reversed(tree["nodes"][1:]):
            owner, parent = owners[part["id"]], owners[part["parentId"]]
            parent.end = max(parent.end, owner.end)
        for node in owners.values():
            node.tokens = self._size(doc.read(node.start, node.end))

    def _add_passages(self, owner, start, end):
        doc = owner.doc
        while start <= end:
            if not doc.lines[start - 1].strip():
                start += 1
                continue
            last = start
            while last < end and doc.lines[last].strip() and self._size(doc.read(start, last + 1)) <= PASSAGE_TOKENS:
                last += 1
            identifier = f"P{len(self.passages) + 1:04d}"
            text = doc.read(start, last)
            node = Node(
                identifier, "passage", doc, start, last, owner.path, owner.document_id, owner.id, self._size(text)
            )
            self._register(node, owner.id)
            self.passages.append(node)
            path = " / ".join((doc.name, *owner.path))
            self.db.execute("INSERT INTO passages(path,body) VALUES(?,?)", (path, text))
            start = last + 1

    def _scope(self, name):
        if name is None:
            return None
        node = self.nodes.get(name)
        if not node or node.kind == "passage":
            raise ValueError("Scope must be a document or section ID from this library")
        return node

    def _search(self, query, scope):
        if not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError(f"Supply between 1 and {QUERY_CHARS} query characters")
        terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))
        useful = [term for term in terms if term not in STOP] or terms
        expression = " OR ".join(f'"{term}"' for term in useful[:64])
        if not expression:
            return []
        # A scoped search applies the same ranking, taking its first matching descendants rather than filtering top 3.
        rows = self.db.execute(
            "SELECT rowid FROM passages WHERE passages MATCH ? ORDER BY bm25(passages),rowid", (expression,)
        )
        found = []
        for (ordinal,) in rows:
            node = self.passages[ordinal - 1]
            if scope and (
                scope.document_id != node.document_id or not scope.start <= node.start <= node.end <= scope.end
            ):
                continue
            found.append(node)
            if len(found) == HITS:
                break
        return found

    def _view(self, arm, matches):
        lines = [f"{len(matches)} ranked passage(s)."]
        if arm == "flat":
            for rank, n in enumerate(matches, 1):
                lines.extend(
                    [f"{rank}. {n.id} | section {n.section_id} | document {n.document_id}", n.excerpt(n.start, n.end)]
                )
        else:
            # Group consecutive hits. If the ranking revisits a document, repeat its header rather than moving evidence.
            for did, streak in groupby(enumerate(matches, 1), key=lambda pair: pair[1].document_id):
                doc = self.nodes[did]
                lines.append(f"Document {did} | {doc.doc.name} | {doc.tokens} tokens")
                for sid, hits in groupby(streak, key=lambda pair: pair[1].section_id):
                    sec = self.nodes[sid]
                    lines.append(f"  Section {sid} | {' › '.join(sec.path) or 'Document body'} | {sec.tokens} tokens")
                    for rank, n in hits:
                        lines.extend([f"    {rank}. {n.id} | {n.tokens} tokens", n.excerpt(n.start, n.end)])
        return "\n".join(lines)

    def _outline(self, scope, cursor):
        parent = scope.id if scope else None
        children = self.children.get(parent, ())
        if not 0 <= cursor <= len(children):
            raise ValueError("Outline cursor outside this scope")
        end = min(cursor + OUTLINE_ENTRIES, len(children))
        lines = ["Library" if scope is None else f"{scope.id} | {scope.doc.name} | {' › '.join(scope.path)}"]
        for name in children[cursor:end]:
            n = self.nodes[name]
            title = (
                n.doc.name
                if n.kind == "document"
                else n.path[-1]
                if n.kind == "section"
                else f"lines {n.start}–{n.end}"
            )
            lines.append(f"{n.kind} {name} | {title} | {n.tokens} tokens")
        if end < len(children):
            lines.append(f"next_cursor={end}")
        return {"view": "\n".join(lines), "hits": [], "evidence": []}

    def _read(self, identifier, start_line, budget):
        node = self.nodes.get(identifier)
        if not node:
            raise ValueError("Unknown ID in this library")
        start = node.start if start_line is None else start_line
        if not node.start <= start <= node.end or not 1 <= budget <= READ_TOKENS:
            raise ValueError(f"Use a line within the referenced range and a source budget of 1 through {READ_TOKENS}")
        if self._size(node.doc.read(start, start)) > budget:
            raise ValueError("Requested budget cannot fit the first complete line. Increase max_tokens.")
        end = start
        while end < node.end and self._size(node.doc.read(start, end + 1)) <= budget:
            end += 1
        view = node.excerpt(start, end)
        if end < node.end:
            view += f"\nnext_start_line={end + 1}"
        return {"view": view, "hits": [], "evidence": [node.trace(start, end)]}

    def call(self, arm, name, arguments):
        if arm not in ARMS:
            raise ValueError("Unknown study arm")
        spec = next((entry["inputSchema"] for entry in TOOL_SCHEMA if entry["name"] == name), None)
        if not spec or not isinstance(arguments, dict):
            raise ValueError("Unknown tool or malformed arguments")
        props = spec["properties"]
        if arguments.keys() - props.keys() or not set(spec["required"]) <= arguments.keys():
            raise ValueError(f"Invalid arguments for {name}")
        for key, value in arguments.items():
            expected = str if props[key]["type"] == "string" else int
            if type(value) is not expected:
                raise ValueError(f"{key} must have type {props[key]['type']}")
        if name == "read":
            return self._read(arguments["id"], arguments.get("start_line"), arguments.get("max_tokens", READ_TOKENS))
        scope = self._scope(arguments.get("scope"))
        if name == "outline":
            return self._outline(scope, arguments.get("cursor", 0))
        matches = self._search(arguments["query"], scope)
        return {
            "view": self._view(arm, matches),
            "evidence": [n.trace(n.start, n.end) for n in matches],
            "hits": [n.hit() for n in matches],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("query")
    parser.add_argument("--arm", choices=ARMS, default="structure")
    args = parser.parse_args()
    lib = Library(args.corpus)
    try:
        print(lib.call(args.arm, "search", {"query": args.query})["view"])
    finally:
        lib.close()
