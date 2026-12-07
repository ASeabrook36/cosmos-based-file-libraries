"""Precompute whether an authored title participates in a cross-file source mention."""

from demo.library_transfer.reader.engine import HEADING
from demo.library_transfer.title_links.reader import Names


class TitleLinkGate:
    def __init__(self, engine):
        titles = {
            doc: engine.titles[doc]
            for doc, lines in engine.lines.items()
            if any((m := HEADING.match(line)) and len(m[1]) == 1 for line in lines)
        }
        self.names = Names(titles)
        has_body = {a.doc for a in engine.atoms if not a.head}
        self.connected = set()
        for atom in engine.atoms:
            if atom.head:
                continue
            for other in self.names.match(atom.text):
                if other != atom.doc and other in has_body:
                    self.connected.update((atom.doc, other))

    def applies(self, question):
        return any(doc in self.connected for doc in self.names.match(question))
