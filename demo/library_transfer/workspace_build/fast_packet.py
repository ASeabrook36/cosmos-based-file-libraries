"""Count a citation's stable prefix once while preserving the frozen cl100k output byte for byte."""

from demo.library_transfer.claim_evidence.reader import Packet
from demo.library_transfer.reader.engine import tokens


class CitationTail(Packet):
    def __init__(self, pages, seen, number):
        super().__init__(pages)
        self.seen = seen
        self.number = number

    def render(self, ranges):
        doc = self.pages[ranges[0].doc]
        body = "\n".join(doc["text"][r.start : r.end] for r in ranges)
        return f"{self.number}] {doc['title']}\n{body}"


class FastPacket(Packet):
    def __init__(self, pages):
        super().__init__(pages)
        self.prefix_tokens = None

    def add(self, spans, cap, *, trim=False):
        if self.used >= cap or not spans:
            return False
        if self.prefix_tokens is None:
            prefix = "\n\n".join(self.parts)
            if prefix:
                prefix += "\n\n"
            # The cl100k regex separates the letter S from the numeric citation ID.
            self.prefix_tokens = tokens(prefix + "[S")
        available = cap - self.prefix_tokens
        if available <= 0:
            return False
        number = len(self.parts) + 1
        title = self.pages[spans[0].doc]["title"]
        # A terminal ASCII letter or digit also has a pretoken boundary before the newline.
        if title and title[-1].isascii() and title[-1].isalnum() and tokens(f"{number}] {title}") >= available:
            return False
        tail = CitationTail(self.pages, self.seen, number)
        if not tail.add(spans, available, trim=trim):
            return False
        self.parts.append("[S" + tail.parts[0])
        self.blocks.append(tail.blocks[0])
        self.used = self.prefix_tokens + tail.used
        self.prefix_tokens = None
        return True
