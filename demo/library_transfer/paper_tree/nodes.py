"""Build fixed windows and publisher-described trees over original source character offsets."""

from bisect import bisect_right
from dataclasses import dataclass

from demo.library_transfer.reader.engine import TOK


@dataclass(frozen=True)
class Node:
    lo: int
    hi: int
    path: tuple = ()
    depth: int = 1


class Source:
    def __init__(self, text):
        self.text = text
        ids = TOK.encode_ordinary(text)
        decoded, self.chars = TOK.decode_with_offsets(ids)
        assert text == decoded
        self.chars.append(len(text))
        self.lines = [0]
        self.lines.extend(i + 1 for i, c in enumerate(text) if c == "\n")

    def windows(self, size, overlap=0):
        arr = []
        for i in range(0, len(self.chars) - 1, size - overlap):
            j = min(i + size, len(self.chars) - 1)
            if self.chars[j] > self.chars[i]:
                arr.append(Node(self.chars[i], self.chars[j]))
            if j == len(self.chars) - 1:
                break
        return arr

    def line(self, index):
        return bisect_right(self.lines, index)


def sections(src):
    units = []
    for off, line in zip(src.lines, src.text.splitlines(), strict=True):
        if line.startswith("## "):
            path = tuple(p.strip() for p in line[3:].split(" ::: ") if p.strip())
            if path:
                units.append((off, path))
    if not units:
        return [Node(0, len(src.text))], [Node(0, len(src.text))]
    units[0] = (0, units[0][1])
    blocks = [
        Node(a, units[i + 1][0] if i + 1 < len(units) else len(src.text), path, len(path))
        for i, (a, path) in enumerate(units)
    ]
    nodes = []
    for level in range(1, max(n.depth for n in blocks) + 1):
        current = None
        for n in blocks:
            path = n.path[:level] if n.depth >= level else None
            if current and current.path == path:
                current = Node(current.lo, n.hi, path, level)
            else:
                if current:
                    nodes.append(current)
                current = Node(n.lo, n.hi, path, level) if path else None
        if current:
            nodes.append(current)
    # A parent may have its own body before any explicitly named subsection.
    return blocks, sorted(set(nodes + blocks), key=lambda n: (n.lo, -n.hi, n.depth, n.path))


def shuffled(blocks):
    # Each branch includes a same-path body preceding child sections in the publisher's text.
    # Reverse all contiguous sibling components recursively. Preserve source-length vectors exactly.
    def reorder(part, depth):
        groups = []
        for node in part:
            key = node.path[: depth + 1]
            if not groups or groups[-1][0] != key or len(key) <= depth:
                groups.append((key, [node]))
            else:
                groups[-1][1].append(node)
        out = []
        for key, group in reversed(groups):
            out += reorder(group, depth + 1) if len(group) > 1 and len(key) > depth else group
        return out

    ordered = reorder(blocks, 0)
    start = 0
    moved = []
    for n in ordered:
        end = start + n.hi - n.lo
        moved.append(Node(start, end, n.path, n.depth))
        start = end
    branches = []
    for level in range(1, max(x.depth for x in moved) + 1):
        prev = None
        for n in moved:
            key = n.path[:level] if n.depth >= level else None
            if prev and prev.path == key:
                prev = Node(prev.lo, n.hi, key, level)
            else:
                if prev:
                    branches.append(prev)
                prev = Node(n.lo, n.hi, key, level) if key else None
        if prev:
            branches.append(prev)
    return moved, sorted(set(branches + moved), key=lambda n: (n.lo, -n.hi, n.depth))
