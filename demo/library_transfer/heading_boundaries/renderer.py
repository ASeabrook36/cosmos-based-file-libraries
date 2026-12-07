"""Conservative section-boundary rules for a pre-ranked sequence of original evidence spans."""

from bisect import bisect_right

from demo.library_transfer.claim_evidence import heading_only, reader
from demo.library_transfer.reader.engine import tokens

VARIANTS = ("oneSection", "localCitations", "retainAllBody")


def runs(index, body):
    """Yield original spans grouped by the native section that governs the first nonspace character."""
    active = None
    group = []
    for span in body:
        text = index.pages[span.doc]["text"]
        starts, _ = index.sections[span.doc]
        pos = span.start
        while pos < span.end:
            first = pos
            while first < span.end and text[first].isspace():
                first += 1
            if first == span.end:
                if group:
                    group.append(reader.Span(span.doc, pos, span.end))
                else:
                    group = [reader.Span(span.doc, pos, span.end)]
                break
            i = bisect_right(starts, first) - 1
            stop = starts[i + 1] if i + 1 < len(starts) else span.end
            end = min(stop, span.end)
            assert pos < end
            if active is not None and i != active:
                yield group
                group = []
            active = i
            group.append(reader.Span(span.doc, pos, end))
            pos = end
    if group:
        yield group


class Gate:
    def __init__(self, index):
        self.index = index
        self.pages = index.pages

    def context(self, body, variant, seen):
        if len(list(runs(self.index, body))) > 1:
            return []
        return self.index.context(body, variant, seen)


def add_local(packet, group, prefix, cap):
    doc = group[0].doc
    before = len(packet.seen[doc])
    if not packet.add([*prefix, *group], cap, trim=True):
        return
    if prefix and not any(a < r.end and r.start < b for _, a, b in packet.blocks[-1] for r in group):
        # The inherited cap must never yield a prefix without body content.
        packet.parts.pop()
        packet.blocks.pop()
        del packet.seen[doc][before:]
        packet.used = tokens("\n\n".join(packet.parts))
        packet.add(group, cap, trim=True)


def local(index, blocks, cap):
    packet = reader.Packet(index.pages)
    for block in blocks:
        previous = None
        for group in runs(index, [reader.Span(*x) for x in block]):
            if packet.used >= cap:
                return packet
            doc = group[0].doc
            path = index.context(group, "path", packet.seen[doc])
            if previous is not None:
                path = [s for s in path if s.start >= previous]
            assert all(s.end <= group[0].start for s in path)
            add_local(packet, group, path, cap)
            previous = group[-1].end
    return packet


def retains(packet, blocks):
    return not any(any(reader.gaps(reader.Span(d, a, b), packet.seen[d])) for block in blocks for d, a, b in block)


def package(index, blocks, cap, variant):
    if variant == "oneSection":
        return heading_only.package(Gate(index), blocks, cap, "path"), False
    if variant not in ("localCitations", "retainAllBody"):
        raise ValueError(variant)
    result = local(index, blocks, cap)
    if variant == "retainAllBody" and not retains(result, blocks):
        return heading_only.package(index, blocks, cap, "original"), True
    return result, False
