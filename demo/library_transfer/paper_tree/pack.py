"""Render only original source, with one citation per contiguous card and an exact cl100k ceiling."""

from bisect import bisect_left

from demo.library_transfer.reader.engine import tokens


def subtract(lo, hi, used):
    todo = []
    for a, b in sorted(used):
        if b <= lo:
            continue
        if a >= hi:
            break
        if lo < a:
            todo.append((lo, min(a, hi)))
        lo = max(lo, b)
    if lo < hi:
        todo.append((lo, hi))
    return todo


class Packet:
    def __init__(self, src, doc, cap):
        self.src, self.doc, self.cap = src, doc, cap
        self.spans = []
        self.parts = []
        self.used = 0
        self.trace = []

    def card(self, a, b):
        return f"[{self.doc}:L{self.src.line(a)}-L{self.src.line(b - 1)}]\n" + self.src.text[a:b]

    def proposal(self, rs):
        parts = [self.card(a, b) for a, b in rs]
        return tokens("\n\n".join(self.parts + parts)), parts

    def apply(self, node, rs, total, parts, kind, anchor):
        assert rs and self.used <= total <= self.cap
        self.spans.extend(rs)
        self.parts.extend(parts)
        self.trace.append(
            dict(
                kind=kind,
                level=node.depth,
                node=[node.lo, node.hi],
                anchor=[anchor.lo, anchor.hi],
                added=rs,
                visibleTokenDelta=total - self.used,
            )
        )
        self.used = total

    def full(self, node, anchor):
        rs = subtract(node.lo, node.hi, self.spans)
        if not rs:
            return False
        count, parts = self.proposal(rs)
        if count <= self.cap:
            self.apply(node, rs, count, parts, "whole", anchor)
            return True
        return False

    def crop(self, node, anchor):
        if self.cap - self.used < 15:
            return False
        a, b = max(node.lo, anchor.lo), min(node.hi, anchor.hi)
        if a >= b:
            return False
        mid = (a + b) // 2
        gaps = subtract(node.lo, node.hi, self.spans)
        # Respect the overlap of locator and contiguous undisplayed source.
        good = [(lo, hi) for lo, hi in gaps if lo < b and hi > a]
        if not good:
            return False
        lo, hi = min(good, key=lambda p: (abs(min(max(mid, p[0]), p[1] - 1) - mid), p[0]))
        mid = min(max(mid, lo), hi - 1)
        bounds = self.src.chars
        left, right = bisect_left(bounds, lo), bisect_left(bounds, hi)
        pivot = bisect_left(bounds, mid)
        low, high, best = 1, right - left + 1, None
        while low <= high:
            width = (low + high) // 2
            beg = max(left, min(pivot - width // 2, right - width))
            end = min(right, beg + width)
            x, y = max(lo, bounds[beg]), min(hi, bounds[end])
            if x >= y:
                low = width + 1
                continue
            count, parts = self.proposal([(x, y)])
            if count <= self.cap:
                best = (x, y, count, parts)
                low = width + 1
            else:
                high = width - 1
        if best:
            x, y, count, parts = best
            self.apply(node, [(x, y)], count, parts, "anchored excerpt", anchor)
            return True
        return False


def direct(src, doc, cap, nodes, order, locators, strict):
    packet = Packet(src, doc, cap)
    for i in order:
        node = nodes[i]
        if cap - packet.used < 15:
            break
        if not subtract(node.lo, node.hi, packet.spans):
            continue
        anchor = node if strict else next(n for n in locators if n.lo < node.hi and n.hi > node.lo)
        if not packet.full(node, anchor) and not strict:
            packet.crop(node, anchor)
    return packet


def tree(src, doc, cap, locators, parents):
    packet = Packet(src, doc, cap)
    for anchor in locators:
        if cap - packet.used < 15:
            break
        pivot = (anchor.lo + anchor.hi) // 2
        if any(a <= pivot < b for a, b in packet.spans):
            continue
        candidates = sorted((n for n in parents if n.lo <= pivot < n.hi), key=lambda n: (n.lo - n.hi, n.depth))
        if any(packet.full(n, anchor) for n in candidates):
            continue
        packet.crop(candidates[-1] if candidates else anchor, anchor)
    return packet
