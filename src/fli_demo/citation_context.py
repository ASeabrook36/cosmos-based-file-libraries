"""Resolve a cited original range to its printed column labels, heading and edition already delivered."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from .section_discovery import load_sections
from .source_context import Line, SourceContext
from .source_view import expand

# A local edition declaration must be attached to the document's own heading and name its role explicitly.
EDITION = re.compile(
    r"^\s*(?:[*_]{0,2})(?:version|edition|effective(?:\s+(?:date|from|on))?|"
    r"valid\s+from|in\s+force\s+from)\b\s*[:—–-]?\s+\S",
    re.I,
)
BRACKET = re.compile(r"\[([^\[\]\n]{1,1200})\]")


class CitationContext:
    def __init__(self, corpus: Path):
        sections = load_sections(corpus)
        self.context = SourceContext(sections)
        self.owners = {(s.document.name, n): s for s in sections for n in range(s.start, s.end + 1)}
        self.editions = defaultdict(list)
        for s in sections:
            # Do not borrow a paragraph from a sibling heading, find a "last updated" date, or choose between editions.
            if len(s.path) != 2:
                continue
            for n in range(s.start + 1, min(s.end + 1, s.start + 7)):
                value = s.document.lines[n - 1].strip()
                if not value:
                    continue
                if EDITION.match(value) and len(value) <= 180:
                    self.editions[s.reference].append(Line(s, n))
                else:
                    break
        documents = {s.document.name for s in sections}
        names = "|".join(re.escape(n) for n in sorted(documents, key=lambda n: (-len(n), n)))
        self.citation = re.compile(r"(?<![\w.-])(" + names + r"):L([1-9]\d*)(?:[-–]L?([1-9]\d*))?")

    def visible(self, rows):
        seen = set()
        for r in rows:
            section = self.context.sections.get(r.get("reference"))
            first, last = r["start_line"], r["end_line"]
            if (
                section is None
                or section.document.name != r["document"]
                or section.document.sha256 != r["source_sha256"]
                or list(section.path) != r["heading_path"]
                or not section.start <= first <= last <= section.end
                or section.document.read(first, last) != r["text"]
            ):
                raise ValueError("Cannot attach labels to a stale or inexact original source")
            seen.update((r["document"], n) for n in range(first, last + 1))
        return seen

    def bindings(self, name, first, last, seen):
        if not 1 <= last - first + 1 <= 40 or any((name, n) not in seen for n in range(first, last + 1)):
            return []
        owner = self.owners[name, first]
        if self.owners[name, last].reference != owner.reference:
            return []
        ancestry = self.context.ancestry[owner.reference]
        headers = {h.key: h for n in range(first, last + 1) if (h := self.context.tables.get((name, n)))}
        if len(headers) > 1:
            return []
        candidates = [("table_columns", h) for h in headers.values()]
        if ancestry:
            # Two separately labelled edition lines require an authoring decision and cannot be resolved here.
            editions = self.editions.get(ancestry[0].section.reference, [])
            if len(editions) == 1:
                candidates.append(("printed_edition", editions[0]))
            candidates.extend([("section_heading", ancestry[-1]), ("document_heading", ancestry[0])])
        links = []
        used = set()
        for relation, line in candidates:
            if line.key in seen and line.key not in used and not first <= line.number <= last:
                s = line.section.evidence(line.number, line.number)
                links.append({"relation": relation, "source": s})
                used.add(line.key)
        return links

    def resolve(self, answer, rows):
        seen = self.visible(rows)
        links = {}
        for m in self.citation.finditer(answer):
            ref = m[0]
            bound = self.bindings(m[1], int(m[2]), int(m[3] or m[2]), seen)
            if bound:
                links[ref] = bound
        used = {}

        def add_labels(group):
            inside = group[1]
            anchors = list(self.citation.finditer(inside))
            # A Markdown link label or descriptive bracket is prose; render only bracketed source-reference lists.
            residue = self.citation.sub("", inside)
            if not anchors or residue.strip(" \t,;/|`"):
                return group[0]
            extra = []
            known = {(m[1], int(m[2]), int(m[3] or m[2])) for m in anchors}
            for m in anchors:
                for link in links.get(m[0], []):
                    s = link["source"]
                    if any(d == s["document"] and lo <= s["start_line"] <= s["end_line"] <= hi for d, lo, hi in known):
                        continue
                    known.add((s["document"], s["start_line"], s["end_line"]))
                    extra.append(s["citation"])
                    used.setdefault(m[0], []).append(link)
            return "[" + inside + (", " + ", ".join(extra) if extra else "") + "]"

        rendered = BRACKET.sub(add_labels, answer)
        return {"answer": rendered, "sourceLinks": used}


def trace_rows(trace):
    for call in trace["calls"]:
        result = call.get("result")
        if call.get("status") != "completed" or not result or result.get("is_error") or result.get("isError"):
            continue
        packet = result.get("structured_content") or result.get("structuredContent")
        if packet is None:
            packet = json.loads(result["content"][0]["text"])
        if "documents" in packet:
            packet = expand(packet)
        yield from packet.get("sources", [])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--trace", type=Path, required=True, help="A source-bound trace from ask_section_library.py")
    ap.add_argument("--json", action="store_true", help="Show exact original text, revisions and source relationships")
    args = ap.parse_args()
    t = json.loads(args.trace.read_text())
    result = CitationContext(args.corpus).resolve(t["answer"], trace_rows(t))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["answer"])


if __name__ == "__main__":
    main()
