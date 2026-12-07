"""Keep one globally ranked source and follow at most one query-relevant printed reference."""

import argparse
import calendar
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .section_discovery import HITS, STOP
from .section_links_mcp import CODE, HEADING, LinkedLibrary, codes
from .section_mcp import Server, serve

ARM = "anchored_evidence"
# A calendar match by itself cannot select a topic. Dates and all other source
# details remain visible to the reader and continue to participate in global FTS.
NO_TOPIC = (
    STOP
    | set(
        "after also because before being both could date day does each end first from have into its may must one "
        "other our second should some that their them then there these they this those through two until was were "
        "whether which while who will would year yes you your".split()
    )
    | {word.casefold() for word in (*calendar.month_name, *calendar.month_abbr, *calendar.day_name, *calendar.day_abbr)}
)


def topic(text):
    text = CODE.sub(lambda m: " " if codes(m[0]) else m[0], text)
    return {w for w in re.findall(r"[^\W\d_]+", text.casefold()) if len(w) > 2 and w not in NO_TOPIC}


@dataclass(frozen=True)
class IndexedLine:
    number: int
    text: str
    words: set[str]
    context: set[str]
    context_lines: tuple[int, ...]
    codes: set[str]


def section_lines(section):
    source = section.document.lines
    table_header = None
    indexed = []
    for number in range(section.start, section.end + 1):
        line = source[number - 1].strip()
        if not line.startswith("|"):
            table_header = None
        elif number < section.end and re.match(r"^\s*\|\s*:?-{3,}", source[number]):
            table_header = number
        if not line or re.fullmatch(r"[\s|:\-]+", line):
            indexed.append(None)
            continue
        surrounding = {number}
        if HEADING.match(source[section.start - 1]):
            surrounding.add(section.start)
        if table_header:
            surrounding.add(table_header)
        if HEADING.match(line):
            # A label printed as a heading points to the text beneath it.
            next_line = next((n for n in range(number + 1, section.end + 1) if source[n - 1].strip()), None)
            if next_line:
                surrounding.add(next_line)
        positions = tuple(sorted(surrounding))
        context = " ".join(source[n - 1] for n in positions)
        indexed.append(IndexedLine(number, line, topic(line), topic(context), positions, codes(line)))
    return indexed


class AnchoredLibrary(LinkedLibrary):
    def __init__(self, corpus: Path):
        super().__init__(corpus, "linked_evidence")
        self.lines = {}
        frequencies = Counter()
        by_section = {s.reference: section_lines(s) for s in self.sections.values()}
        for row, (section, start, end) in self.passage_rows.items():
            lines = by_section[section.reference][start - section.start : end - section.start + 1]
            self.lines[row] = [line for line in lines if line is not None]
            frequencies.update(set().union(*(line.words for line in self.lines[row])))
        self.weights = {w: math.log1p(len(self.lines) / n) for w, n in frequencies.items()}

    def weight(self, terms):
        return sum(self.weights.get(t, 0) for t in sorted(terms))

    def destinations(self, row, text, literals):
        """Yield only cross-file references visible on this specific seed line."""
        name = self.passage_rows[row][0].document.name
        for literal in sorted(literals):
            if 2 <= len(self.code_documents[literal]) <= max(2, len(self.by_file) // 2):
                for target in sorted(self.by_code[literal]):
                    if self.passage_rows[target][0].document.name != name:
                        yield target, "shared_code", literal
        for ref in self.explicit[row]:
            if ref.literal not in text:
                continue
            for target in self.by_file[ref.file]:
                if ref.section is None or self.passage_rows[target][0].reference == ref.section:
                    yield target, ref.kind, ref.literal

    def selection(self, query):
        ranked = self.ranked_passages(query)
        extra = [(row, {"kind": "global_rank", "rank": i}) for i, row in enumerate(ranked[HITS : HITS + 2], HITS + 1)]
        if len(extra) < 2:
            return extra
        fixed = set(ranked[: HITS + 1])
        asked = topic(query)
        positions = {row: i for i, row in enumerate(ranked)}
        best_key, best = None, None
        for seed_rank, seed in enumerate(ranked[:HITS]):
            for origin in self.lines[seed]:
                src_match = asked & origin.words
                if not src_match:
                    continue
                for target, kind, literal in self.destinations(seed, origin.text, origin.codes):
                    if target in fixed:
                        continue
                    for endpoint in self.lines[target]:
                        if kind == "shared_code" and literal not in endpoint.codes:
                            continue
                        dst_match = asked & endpoint.context
                        if not dst_match or len(src_match | dst_match) < 3:
                            continue
                        left, right = self.weight(src_match), self.weight(dst_match)
                        # Prefer topical agreement at both ends. Shared source
                        # terms such as the name of the issuing desk break ties
                        # between namespaces that reuse the same identifier.
                        balanced = 2 * left * right / (left + right)
                        shared = self.weight((origin.words & endpoint.context) - asked)
                        key = (
                            -balanced,
                            -shared,
                            positions.get(target, len(ranked)),
                            seed_rank,
                            target,
                            origin.number,
                            endpoint.number,
                        )
                        if best_key is not None and best_key <= key:
                            continue
                        best_key = key
                        seed_section, start, end = self.passage_rows[seed]
                        file = seed_section.document.name
                        target_file = self.passage_rows[target][0].document.name
                        best = (
                            target,
                            {
                                "kind": kind,
                                "literal": literal,
                                "seed_citation": f"{file}:L{start}-L{end}",
                                "source_line": f"{file}:L{origin.number}-L{origin.number}",
                                "target_line": f"{target_file}:L{endpoint.number}-L{endpoint.number}",
                                "target_context_line_numbers": list(endpoint.context_lines),
                                "source_query_terms": sorted(src_match),
                                "target_query_terms": sorted(dst_match),
                            },
                        )
        return [extra[0], best or extra[1]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--arm", choices=[ARM], required=True)
    parser.add_argument("--explain", metavar="QUERY")
    options = parser.parse_args()
    try:
        library = AnchoredLibrary(options.corpus)
        if options.explain is not None:
            library.search(options.explain)
            print(json.dumps([{"citation": s["citation"], "selection": r} for s, r in library.extra(options.explain)]))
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
