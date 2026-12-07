"""Search original heading-delimited spans directly and open the source version used to index them."""

import hashlib
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.paper_tree.nodes import Node, Source, sections
from demo.library_transfer.paper_tree.pack import Packet, direct
from demo.library_transfer.reader.engine import HEADING, Hybrid, tokens


@dataclass(frozen=True)
class Section:
    node: Node
    ref: str
    label: str
    cost: int


def markdown_nodes(source):
    heads = []
    offset = 0
    for line in source.text.splitlines(keepends=True):
        if m := HEADING.match(line):
            heads.append((offset, len(m[1]), m[2].strip()))
        offset += len(line)
    if not heads:
        return [Node(0, len(source.text))]
    nodes = []
    if heads[0][0]:
        nodes.append(Node(0, heads[0][0]))
    stack = []
    for i, (start, depth, title) in enumerate(heads):
        while stack and stack[-1][0] >= depth:
            stack.pop()
        stack.append((depth, title))
        path = tuple(title for _, title in stack)
        child_end = heads[i + 1][0] if i + 1 < len(heads) else len(source.text)
        end = next((at for at, level, _ in heads[i + 1 :] if level <= depth), len(source.text))
        nodes.append(Node(start, child_end, path, depth))
        if end != child_end:
            nodes.append(Node(start, end, path, depth))
    return sorted(nodes, key=lambda n: (n.lo, -n.hi, n.depth, n.path))


class SectionIndex:
    def __init__(self, document, raw, encoder, *, publisher_paths=False):
        self.document = document
        self.revision = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n")
        if not text.strip():
            raise ValueError("The selected document has no searchable text")
        self.source = Source(text)
        self.nodes = sections(self.source)[1] if publisher_paths else markdown_nodes(self.source)
        self.leaves = self.source.windows(190, 20)
        self.encoder = encoder
        self.fine = Hybrid([text[n.lo : n.hi] for n in self.leaves], encoder)
        self.index = Hybrid([text[n.lo : n.hi] for n in self.nodes], encoder)
        self.by_ref = {}
        self.by_range = {}
        proto = Packet(self.source, document, 6000)
        for n in self.nodes:
            identity = f"{document}\0{self.revision}\0{n.lo}\0{n.hi}"
            ref = hashlib.sha256(identity.encode()).hexdigest()[:24]
            value = Section(n, ref, " / ".join(n.path) or document, tokens(proto.card(n.lo, n.hi)))
            self.by_ref[ref] = value
            self.by_range[n.lo, n.hi] = value

    def close(self):
        self.fine.db.close()
        self.index.db.close()

    def metadata(self, s):
        node = s.node
        return dict(
            sectionId=s.ref,
            heading=s.label,
            startLine=self.source.line(node.lo),
            endLine=self.source.line(node.hi - 1),
            wholeReadTokens=s.cost,
        )

    def search(self, question, cap):
        vec = self.encoder.encode([question], cache=False)[0]
        ranking = np.argsort(-self.index.scores(question, vec), kind="stable")
        locators = np.argsort(-self.fine.scores(question, vec), kind="stable")
        packet = direct(self.source, self.document, cap, self.nodes, ranking, [self.leaves[i] for i in locators], False)
        selected = []
        for t in packet.trace:
            section = self.by_range[tuple(t["node"])]
            selected.append(dict(**self.metadata(section), read=t["kind"]))
        return dict(
            document=self.document,
            revision=self.revision,
            evidence="\n\n".join(packet.parts),
            evidenceTokens=packet.used,
            sections=selected,
        )

    def open(self, ref, cap, cursor=0):
        if ref not in self.by_ref:
            raise ValueError("Unknown section for this document revision")
        s = self.by_ref[ref]
        lo = s.node.lo + cursor
        if not s.node.lo <= lo < s.node.hi:
            raise ValueError("Cursor outside section")
        packet = Packet(self.source, self.document, cap)
        if not packet.full(Node(lo, s.node.hi), s.node):
            left, right = lo, s.node.hi
            while left < right:
                mid = (left + right + 1) // 2
                if tokens(packet.card(lo, mid)) <= cap:
                    left = mid
                else:
                    right = mid - 1
            if left == lo:
                raise ValueError("The source citation exceeds this read allowance")
            packet.full(Node(lo, left), s.node)
        end = packet.spans[-1][1]
        return dict(
            document=self.document,
            revision=self.revision,
            **self.metadata(s),
            evidence="\n\n".join(packet.parts),
            evidenceTokens=packet.used,
            nextCursor=end - s.node.lo if end < s.node.hi else None,
        )
