"""Offer exact follow-up calls only when an observed passage can expose additional original lines."""

import argparse
import re
from pathlib import Path

from .file_library_mcp import FileLibraryServer, covered, materialize
from .governing_context import GoverningContext
from .section_mcp import serve
from .source_context import words

SCOPE = re.compile(r"\b(except|unless|override|provided that|whereas|supersed\w*|effective|does not apply)\b", re.I)
STRUCTURAL = {"source_heading", "table_columns", "local_effective_statement", "printed_source_metadata"}


class GuidedLibraryServer(FileLibraryServer):
    def __init__(self, corpus, mode="guided", max_calls=None):
        if mode not in ("adaptive", "guided"):
            raise ValueError("Use adaptive or guided navigation")
        super().__init__(corpus, "adaptive", max_calls)
        self.guided = mode == "guided"
        self.table_headers = {h.key for h in self.local.tables.values()}

    def suggestions(self, sources, query):
        seen = covered([row for row, _ in self.history.values()])
        if self.governing is None:
            self.governing = GoverningContext(self.local)
        terms = {w for w in words(query) if len(w) > 3}
        registers, sections = [], []
        for priority, anchor in enumerate(sources):
            reference = anchor["citation"]
            source = self.library.sections[anchor["reference"]]
            matches = self.governing.attachments([anchor], query)
            novel_governing = {
                key
                for key, (line, relation, _) in matches.items()
                if key not in seen
                and key not in self.table_headers
                and relation not in STRUCTURAL
                and line.text.strip()
                and not line.text.lstrip().startswith("#")
            }
            if novel_governing:
                returned = materialize(matches, covered([anchor]))
                unseen = covered(returned) - seen
                registers.append((priority, -len(novel_governing), reference, len(unseen)))
            # Opening a section starts at its beginning. Suggest it only when the first page contains
            # all of the relevant remainder and the original content is inexpensive to inspect.
            if source.end - source.start > 90:
                continue
            name = source.document.name
            missing = [
                n
                for n in range(source.start, source.end + 1)
                if (name, n) not in seen and source.document.lines[n - 1].strip()
            ]
            if not (1 <= len(missing) <= 12):
                continue
            extra = "".join(source.document.lines[n - 1] for n in missing)
            if len(extra) > 1000:
                continue
            relevant = len(terms.intersection(words(extra))) + bool(SCOPE.search(extra))
            if relevant and self.library.read(source.reference)["complete_section"]:
                sections.append((-relevant, len(extra), priority, reference, len(missing)))
        choices = []
        if registers:
            _, _, citation, count = min(registers)
            choices.append(
                {
                    "tool": "inspect_context",
                    "arguments": {"citation": citation, "query": query},
                    "available": "Additional original register or edition lines",
                    "unseenLines": count,
                }
            )
        if sections:
            _, _, _, citation, count = min(sections)
            choices.append(
                {
                    "tool": "open_section",
                    "arguments": {"citation": citation},
                    "available": "Short remainder of this original section",
                    "unseenNonblankLines": count,
                }
            )
        return choices

    def call(self, name, args):
        packet = super().call(name, args)
        if self.guided and name == "search_passages" and self.remaining != 0:
            # The three original ranked hits precede automatic additions. With fewer
            # hits, restrict anchors to the actual ranker output.
            count = len(self.library.search(args["query"])["sources"])
            hints = self.suggestions(packet["sources"][:count], args["query"])
            if hints:
                packet["nextReads"] = hints
        return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--mode", choices=("adaptive", "guided"), default="guided")
    p.add_argument("--max-calls", type=int)
    a = p.parse_args()
    serve(GuidedLibraryServer(a.corpus, a.mode, a.max_calls))


if __name__ == "__main__":
    main()
