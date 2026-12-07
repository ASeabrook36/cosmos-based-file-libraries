"""Choose the reading operation from an explicit scope or an original named relationship."""

import time
from pathlib import Path

from demo.library_transfer.allocator import CompactReader
from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.title_links.reader import Links


class LibraryReader:
    def __init__(self, corpus, encoder, titles):
        if not titles:
            titles = {}
            for source in Path(corpus).rglob("*.md"):
                heading = next((s[2:].strip() for s in source.read_text().splitlines() if s.startswith("# ")), "")
                if heading:
                    titles[source.relative_to(corpus).as_posix()] = {"title": heading}
        self.library = ScopedLibrary(corpus, encoder, titles)
        self.links = Links(self.library.global_index)
        self.compact = CompactReader(self.library.global_index)
        self.connected = set()
        for k, target in self.links.edges:
            self.connected.update([self.library.global_index.atoms[k].doc, target])

    def packet(self, question, budget=900, document=None):
        start = time.perf_counter()
        scope = self.library.resolver.resolve(question)
        if document is not None and document not in self.library.global_index.docs:
            raise ValueError("Unknown document")
        selected = document or scope.document
        if selected:
            packet = self.library.get_engine(selected).packet(scope.query, "nearby", budget)
            route = "named_file"
        elif any(doc in self.connected for doc in self.links.names.match(question)):
            packet = self.links.packet(question, "linked", min(800, budget))
            packet = compact_locations(packet, self.library.global_index.lines)
            route = "named_relationship"
        else:
            packet = self.compact.packet(question, budget)
            route = "section"
        return {**packet, "route": route, "retrievalMs": (time.perf_counter() - start) * 1000}

    def close(self):
        self.links.close()
        self.library.close()
