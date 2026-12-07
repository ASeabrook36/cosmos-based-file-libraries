"""Follow an authored directory-and-code reference from source already delivered in this session."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from demo.structure_visibility import reader as base
from fli_demo.file_library_mcp import CITE
from fli_demo.section_links_mcp import CODE, MD_LINK, slug

ARMS = ("current", "follow")
FOLLOW_TOOL = base.tool(
    "follow_reference",
    "Follow an explicit code and named directory from a source already returned. Get the exact directory entry "
    "with original filename and lines. Supply code and/or directory to choose among multiple references.",
    {
        "id": {
            "type": "string",
            "description": "A delivered passage ID or original filename:Lx-Ly containing the reference.",
        },
        "code": {"type": "string", "description": "Code printed in that source."},
        "directory": {"type": "string", "description": "Directory or register name printed in that source."},
    },
    ["id"],
)
DIRECTORY_WORD = re.compile(r"\b(directory|directories|register|index|list|roster|catalogue|catalog)\b", re.I)
LEADING_KEY = re.compile(r"^(?:[-*+]\s+)?[*`]*(?P<key>[A-Z0-9][A-Z0-9/-]*)[*`]*\s*(?:[:|–—]|\s-\s)\s*\S")
LINK = re.compile(r"!?\[[^\]\n]*\]\([^\n)]*\)")
# Deliberately bind by an explicit grammatical connection, never by the nearest code on a line.
BEFORE = re.compile(rf"(?P<key>{CODE.pattern})[`*]*\s+(?i:in|from|under|of|at|via|against)\s+(?i:the\s+)?[`*]*$")
AFTER = re.compile(
    rf"^(?:['’]s)?[`*]*\s*[,(:–—-]?\s*(?:(?i:entry|code|route|item|record|key)\s+)?[`*]*(?P<key>{CODE.pattern})"
)
SOURCE_CAP = base.READ_TOKENS
JOINED_TITLES = re.compile(r"\s*(?:,\s*(?:(?:and|or)\s+)?|(?:and|or|/)\s+)(?:the\s+)?", re.I)
JOINED_CODES = re.compile(rf"(?P<key>{CODE.pattern})\s*(?:,\s*)?(?i:and|or|/)\s*$")
OTHER_DIRECTORY = re.compile(
    r"^\s*(?:,\s*)?(?i:or|and|/)\s+(?i:the\s+)?(?:[A-Z][\w-]*\s+){0,8}"
    r"(?i:directory|register|index|list|roster|catalogue|catalog)\b"
)


def tools_for(arm):
    if arm not in ARMS:
        raise ValueError("Unknown reader arm")
    return [*base.TOOL_SCHEMA, FOLLOW_TOOL] if arm == "follow" else list(base.TOOL_SCHEMA)


def normalize(label):
    return " ".join(label.casefold().split()).removeprefix("the ")


def entry_key(label):
    clean = label.strip().strip("*`").strip()
    match = LEADING_KEY.match(clean)
    key = match["key"] if match else clean
    return key if CODE.fullmatch(key) and any(ch.isdigit() for ch in key) else ""


@dataclass(frozen=True)
class Entry:
    node_id: str
    first: int
    last: int
    header: int | None = None


def empty(message):
    return {"view": message, "hits": [], "evidence": []}


class Library(base.Library):
    """One immutable corpus index shared by independent reader sessions."""

    def __init__(self, corpus: Path):
        super().__init__(corpus)
        try:
            self.documents = {n.doc.name: n for n in self.nodes.values() if n.kind == "document"}
            self.directories = defaultdict(list)
            self.entries = defaultdict(list)
            self.anchors = defaultdict(list)
            self.table_headers = {}
            self.entry_boundaries = defaultdict(list)
            for doc in self.documents.values():
                self._table_headers(doc)
                self._index_children(doc.id, None, None)
            self.name_pattern = self._directory_names()
        except BaseException:
            self.close()
            raise

    def session(self, arm):
        tools_for(arm)
        return Session(self, arm)

    def _index_children(self, parent, directory, current_key):
        for node_id in self.children.get(parent, ()):
            node = self.nodes[node_id]
            if node.kind == "passage":
                if directory and not current_key:
                    self._index_rows(directory, node)
                continue
            label = node.path[-1]
            key = entry_key(label)
            owner = directory
            inside = current_key
            if key and owner:
                self.entry_boundaries[node.document_id].append(node.start)
                self.entries[owner.id, key.casefold()].append(Entry(node.id, node.start, node.end))
                self.anchors[node.doc.name.casefold(), slug(label)].append((owner.id, key))
                inside = key
            elif DIRECTORY_WORD.search(label):
                self.entry_boundaries[node.document_id].append(node.start)
                owner = node
                inside = None
                self.directories[normalize(label)].append(node.id)
            self._index_children(node.id, owner, inside)

    def _table_headers(self, doc):
        previous = header = None
        for number, raw in enumerate(doc.doc.lines, 1):
            line = raw.strip()
            if not line.startswith("|"):
                previous = header = None
                continue
            if all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in line.strip("|").split("|")):
                header = previous
            elif header:
                self.table_headers[doc.id, number] = header
            previous = number

    def _index_rows(self, owner, node):
        for number in range(node.start, node.end + 1):
            line = node.doc.lines[number - 1].strip()
            header = None
            if line.startswith("|") and "|" in line[1:]:
                key = entry_key(line.split("|")[1])
                header = self.table_headers.get((node.document_id, number))
            else:
                match = LEADING_KEY.match(line)
                key = entry_key(match["key"]) if match else ""
            if key:
                self.entries[owner.id, key.casefold()].append(Entry(node.id, number, number, header))

    def _directory_names(self):
        if not self.directories:
            return None
        alternatives = [
            r"\s+".join(re.escape(t) for t in n.split()) for n in sorted(self.directories, key=len, reverse=True)
        ]
        return re.compile(r"(?<![\w-])(?:" + "|".join(alternatives) + r")(?![\w-])", re.I)

    def references(self, text):
        """Return only directory/code pairs jointly asserted by the selected original lines."""
        pairs = set()
        for line in text.splitlines():
            for match in MD_LINK.finditer(line):
                if not match[2]:
                    continue
                targets = self.anchors.get((unquote(match[1]).casefold(), unquote(match[2]).casefold()), ())
                for owner, key in targets:
                    pairs.add((owner, key))
            if not self.name_pattern:
                continue
            prose = LINK.sub(" ", line)
            names = list(self.name_pattern.finditer(prose))
            # A coordination such as "B4 in the first directory or the second directory" names both.
            # Resolve all names in the group before allowing an unqualified follow.
            at = 0
            while at < len(names):
                first = last = names[at]
                owners = list(self.directories[normalize(first.group())])
                at += 1
                while at < len(names) and JOINED_TITLES.fullmatch(prose[last.end() : names[at].start()]):
                    last = names[at]
                    owners.extend(self.directories[normalize(last.group())])
                    at += 1
                if OTHER_DIRECTORY.match(prose[last.end() :]):
                    # A coordinated title was printed but is absent from this library's directory index.
                    continue
                before = BEFORE.search(prose[: first.start()])
                after = AFTER.search(prose[last.end() :])
                if first != last and before and after and before["key"] != after["key"]:
                    # Separate outer keys can be attached to the adjacent printed titles only.
                    for name, match in ((first, before), (last, after)):
                        if entry_key(match["key"]):
                            pairs.update((owner, match["key"]) for owner in self.directories[normalize(name.group())])
                    continue
                keys = {m["key"] for m in (before, after) if m and entry_key(m["key"])}
                # A parallel "X5 or T8 in the directory" also requires an explicit choice.
                while before and (before := JOINED_CODES.search(prose[: before.start()])):
                    if entry_key(before["key"]):
                        keys.add(before["key"])
                pairs.update((owner, key) for owner in owners for key in keys)
        return sorted(pairs)

    def entry_packet(self, owner, key, entry, origin):
        target = self.nodes[entry.node_id]
        boundaries = self.entry_boundaries[target.document_id]
        next_boundary = bisect_right(boundaries, entry.first)
        last = min(entry.last, boundaries[next_boundary] - 1) if next_boundary < len(boundaries) else entry.last
        # Include the directory's printed name and actual table columns when they exist.
        headings = [owner.start]
        if entry.header is not None:
            headings.append(entry.header)
        spans = []
        available = SOURCE_CAP
        for line in dict.fromkeys(headings):
            if not entry.first <= line <= last:
                spans.append((line, line))
                available -= self._size(target.doc.read(line, line))
        if available < self._size(target.doc.read(entry.first, entry.first)):
            raise ValueError("The directory context and first entry line exceed the follow budget. Use read.")
        page = self._read(target.id, entry.first, available)
        end = min(page["evidence"][0]["end_line"], last)
        spans.append((entry.first, end))
        desc = f"Followed {origin} to {key} in {owner.path[-1]} | section {owner.id} | source {target.id}"
        lines = [desc, *(target.excerpt(lo, hi) for lo, hi in spans)]
        if end < last:
            lines.append(f"Continue with read id={target.id} start_line={end + 1}.")
        return {
            "view": "\n".join(lines),
            "evidence": [target.trace(lo, hi) for lo, hi in spans],
            "hits": [],
        }


class Session:
    def __init__(self, library, arm):
        self.library = library
        self.arm = arm
        self.delivered = defaultdict(set)
        self.passage_ids = set()

    def call(self, name, args):
        if name == "follow_reference":
            if self.arm != "follow":
                raise ValueError("Unknown tool")
            result = self._follow(args)
        else:
            result = self.library.call("structure", name, args)
        for span in result["evidence"]:
            self.delivered[span["document"]].update(range(span["start_line"], span["end_line"] + 1))
        self.passage_ids.update(hit["passage_id"] for hit in result["hits"])
        if name == "read" and (n := self.library.nodes.get(args["id"])) and n.kind == "passage":
            self.passage_ids.add(n.id)
        return result

    def _origin(self, identifier):
        if identifier in self.passage_ids:
            n = self.library.nodes[identifier]
            name, first, last = n.doc.name, n.start, n.end
        elif m := CITE.fullmatch(identifier):
            name, first, last = m[1], int(m[2]), int(m[3] or m[2])
        else:
            raise ValueError("Copy a delivered passage ID or original filename:Lx-Ly from this session.")
        allowed = self.delivered.get(name, set())
        if first > last or last - first >= len(allowed) or not all(i in allowed for i in range(first, last + 1)):
            raise ValueError("That source range was not delivered in this session. Copy a delivered filename:Lx-Ly.")
        return self.library.documents[name].doc.read(first, last)

    def _follow(self, args):
        if (
            not isinstance(args, dict)
            or "id" not in args
            or set(args) - {"id", "code", "directory"}
            or any(not isinstance(v, str) or not v.strip() or len(v) > 512 for v in args.values())
        ):
            raise ValueError("Supply a delivered id and optional printed code and directory strings.")
        lib = self.library
        pairs = lib.references(self._origin(args["id"]))
        if "code" in args:
            pairs = [(o, k) for o, k in pairs if k.casefold() == args["code"].strip().casefold()]
        if "directory" in args:
            pairs = [(o, k) for o, k in pairs if normalize(lib.nodes[o].path[-1]) == normalize(args["directory"])]
        if not pairs:
            return empty(
                "No matching explicit directory and code could be resolved from these lines. Try search or read."
            )
        if len(pairs) > 1:
            choices = sorted({f"{lib.nodes[o].path[-1]} / {k}" for o, k in pairs})
            return empty(
                "Ambiguous reference. Select the printed directory and code, or use search when titles repeat. "
                + " | ".join(choices)
            )
        owner, key = pairs[0]
        entries = lib.entries.get((owner, key.casefold()), ())
        if len(entries) != 1:
            status = "No indexed entry" if not entries else "Multiple entries"
            return empty(
                f"{status} for {key} in {lib.nodes[owner].path[-1]}. Inspect section {owner} with read or search."
            )
        return lib.entry_packet(lib.nodes[owner], key, entries[0], args["id"])
