"""A matched source-evidence comparison using one-hop references between documents."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .section_discovery import HITS, STOP, Library
from .section_mcp import Server, serve

ARMS = ("global_evidence", "linked_evidence")
EXTRA = 2
# A source label such as A-27, REQ/42-B, or AB12. Plain dates, decimals, and
# ordinary hyphenated words are not reference codes.
CODE = re.compile(r"(?<![\w/.-])(?:[A-Z][A-Z0-9]{0,11}(?:[-/][A-Z0-9]{1,12}){1,3}|[A-Z]{1,8}\d{1,6})(?![\w/-])")
MD_LINK = re.compile(r"\[[^\]\n]*\]\((?:\./)?([^/\s)#]+\.md)(?:#([^\s)]+))?\)", re.IGNORECASE)
HEADING = re.compile(r"^ {0,3}#{1,6}\s")
Row = int


@dataclass(frozen=True)
class DocumentReference:
    kind: str
    literal: str
    file: str
    section: str | None


def slug(title: str) -> str:
    return re.sub(r"[^\w -]", "", title.casefold()).replace(" ", "-")


def codes(text: str) -> set[str]:
    return {value for value in CODE.findall(text) if any(c.isdigit() for c in value)}


class LinkedLibrary(Library):
    """Candidate relations guide retrieval. Only original passages are citable."""

    def __init__(self, corpus: Path, policy: str, descriptions: Path | None = None):
        if policy not in ARMS:
            raise ValueError("unknown supplemental evidence policy")
        super().__init__(corpus, "descriptions" if descriptions else "headings", descriptions)
        self.policy = policy
        if policy == "global_evidence":
            return
        self.by_file: dict[str, list[Row]] = defaultdict(list)
        self.content_rows: set[Row] = set()
        self.explicit: dict[Row, list[DocumentReference]] = defaultdict(list)
        self.incoming: dict[str, list[tuple[Row, DocumentReference]]] = defaultdict(list)
        self.by_code: dict[str, set[Row]] = defaultdict(set)
        self.row_codes: dict[Row, set[str]] = {}
        self.code_documents: dict[str, set[str]] = defaultdict(set)

        documents = {s.document.name: s.document for s in self.sections.values()}
        names = {name.casefold(): name for name in documents}
        ambiguous_files = {name for name, count in Counter(n.casefold() for n in documents).items() if count > 1}
        for name in ambiguous_files:
            del names[name]

        # Only complete, unique first-level titles can establish a plain-prose
        # document reference. Repeated edition titles need an explicit filename.
        aliases: dict[str, set[str]] = defaultdict(set)
        anchors: dict[tuple[str, str], list[str]] = defaultdict(list)
        for section in self.sections.values():
            anchors[(section.document.name, slug(section.path[-1]))].append(section.reference)
        for name, document in documents.items():
            if title_line := next((line for line in document.lines if line.startswith("# ")), None):
                title = title_line[2:].strip().rstrip("#").strip()
                if len(title.split()) >= 2:
                    aliases[title.casefold()].add(name)
            aliases[name.casefold()].add(name)
        aliases = {a: owners for a, owners in aliases.items() if len(owners) == 1}
        title_pattern = (
            re.compile(
                r"(?<!\w)(?:"
                + "|".join(re.escape(a) for a in sorted(aliases, key=lambda x: (-len(x), x)))
                + r")(?!\w)",
                re.IGNORECASE,
            )
            if aliases
            else None
        )

        for row, (section, start, end) in self.passage_rows.items():
            source = section.document.read(start, end)
            name = section.document.name
            self.by_file[name].append(row)
            if any(line.strip() and not HEADING.match(line) for line in source.splitlines()):
                self.content_rows.add(row)
            self.row_codes[row] = codes(source)
            for code in self.row_codes[row]:
                self.by_code[code].add(row)
                self.code_documents[code].add(name)
            for match in MD_LINK.finditer(source):
                target = names.get(unquote(match[1]).casefold())
                if not target or target == name:
                    continue
                anchor = unquote(match[2]).casefold() if match[2] else None
                refs = anchors.get((target, anchor), []) if anchor else []
                if anchor and len(refs) != 1:
                    continue
                self.explicit[row].append(
                    DocumentReference("markdown_link", match[0], target, refs[0] if refs else None)
                )
            if title_pattern:
                # A malformed or nonlocal link cannot re-enter as a looser title
                # mention. Ignore path-like tokens as filenames in plain prose.
                prose = "\n".join(line for line in source.splitlines() if not HEADING.match(line))
                prose = re.sub(r"\[[^\]\n]*\]\([^\n)]*\)|\S*[/\\]\S+", " ", prose)
                for match in title_pattern.finditer(prose):
                    owners = aliases.get(match[0].casefold())
                    if owners and name not in owners:
                        self.explicit[row].append(
                            DocumentReference("document_name", match[0], next(iter(owners)), None)
                        )
            for ref in self.explicit[row]:
                self.incoming[ref.file].append((row, ref))

    def ranked_passages(self, query: str) -> list[Row]:
        # Reproduce the primary library's FTS5 tokenization and BM25 tie-break.
        terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))
        terms = [term for term in terms if term not in STOP] or terms
        if not terms:
            return []
        expression = " OR ".join(f'"{term}"' for term in terms[:64])
        rows = self.db.execute(
            "SELECT rowid FROM passage_index WHERE passage_index MATCH ? ORDER BY bm25(passage_index), rowid",
            (expression,),
        )
        return [row for (row,) in rows]

    def selection(self, query: str) -> list[tuple[Row, dict]]:
        ranked = self.ranked_passages(query)
        initial = ranked[:HITS]
        extra = ranked[HITS : HITS + EXTRA]
        global_selection = [(row, {"kind": "global_rank", "rank": HITS + i + 1}) for i, row in enumerate(extra)]
        if self.policy == "global_evidence" or not extra:
            return global_selection
        positions = {row: i for i, row in enumerate(ranked)}
        suggestions = []
        for index, seed in enumerate(initial):
            owner, start, end = self.passage_rows[seed]
            seed_file = owner.document.name
            origin = f"{seed_file}:L{start}-L{end}"
            candidates = []
            for ref in self.explicit[seed]:
                for row in self.by_file[ref.file]:
                    if (ref.section is None and row in self.content_rows) or self.passage_rows[row][
                        0
                    ].reference == ref.section:
                        candidates.append((0 if ref.section else 2, 1, ref.kind, ref.literal, row))
            for code in sorted(self.row_codes[seed]):
                frequency = len(self.code_documents[code])
                if 2 <= frequency <= max(2, len(self.by_file) // 2):
                    candidates.extend((1, frequency, "shared_code", code, row) for row in self.by_code[code])
            for row, ref in self.incoming[seed_file]:
                if ref.section is None or ref.section == owner.reference:
                    candidates.append((0 if ref.section else 3, 1, "incoming_" + ref.kind, ref.literal, row))
            for priority, frequency, kind, literal, row in candidates:
                doc = self.passage_rows[row][0].document.name
                if doc == seed_file or row in initial:
                    continue
                # Specific references, rare shared codes, then broader document
                # references. No edition or author is deemed authoritative here.
                key = (priority, frequency, positions.get(row, len(ranked)), index, row, kind, literal)
                suggestions.append((key, row, doc, {"kind": kind, "literal": literal, "seed_citation": origin}))

        # Prefer distinct linked documents so simultaneous editions can compete.
        selected = []
        documents = set()
        for _, row, document, reason in sorted(suggestions, key=lambda item: item[0]):
            if document not in documents:
                selected.append((row, reason))
                documents.add(document)
            if len(selected) == len(extra):
                return selected
        used = {row for row, _ in selected}
        selected.extend((row, reason) for row, reason in global_selection if row not in used)
        return selected[: len(extra)]

    def extra(self, query: str) -> list[tuple[dict, dict]]:
        result = []
        for row, reason in self.selection(query):
            section, start, end = self.passage_rows[row]
            result.append((section.evidence(start, end), reason))
        return result

    def search(self, query: str, *, sections: bool = False) -> dict:
        packet = super().search(query, sections=sections)
        if sections:
            return {
                "kind": "section_discovery",
                "sections": packet["sections"],
                "sources": [s for s, _ in self.extra(query)],
            }
        return packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--arm", choices=ARMS, required=True)
    parser.add_argument("--descriptions", type=Path)
    parser.add_argument(
        "--explain", metavar="QUERY", help="Print the supplemental source locations and selection reasons"
    )
    options = parser.parse_args()
    try:
        library = LinkedLibrary(options.corpus, options.arm, options.descriptions)
        if options.explain is not None:
            library.search(options.explain)
            print(
                json.dumps(
                    [{"citation": s["citation"], "selection": r} for s, r in library.extra(options.explain)],
                    ensure_ascii=False,
                )
            )
            return
        server = Server(library)
        desc, props, required = server.tools["find_sections"]
        server.tools["find_sections"] = (
            desc + " When present, sources are separately labelled original passages with citations.",
            props,
            required,
        )
        serve(server)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Cannot open local library: {error}\n")


if __name__ == "__main__":
    main()
