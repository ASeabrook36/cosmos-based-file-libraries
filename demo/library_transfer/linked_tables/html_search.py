"""Local hybrid search over ordinary HTML passages and source-declared relationships."""

import json
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.reader.engine import Hybrid, tokens

from .html_ingest import HTMLLibrary


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def bounded_prefix(text, cap):
    if tokens(text) <= cap:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if tokens(text[:mid]) <= cap:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo]


@dataclass(frozen=True)
class Excerpt:
    unit_id: str
    start: int
    end: int


@dataclass(frozen=True)
class Passage:
    document: str
    parts: tuple[Excerpt, ...]
    text: str


def passages(document, units):
    units = sorted(units, key=lambda u: u.start_byte)
    original = Source("\n".join(u.text for u in units))
    starts = original.lines
    for win in original.windows(190, 20):
        parts = []
        first = max(0, bisect_right(starts, win.lo) - 1)
        for i in range(first, len(units)):
            start = starts[i]
            if start >= win.hi:
                break
            a = max(0, win.lo - start)
            b = min(len(units[i].text), win.hi - start)
            if b > a:
                parts.append(Excerpt(units[i].id, a, b))
        if parts:
            yield Passage(document, tuple(parts), original.text[win.lo : win.hi])


class HTMLSearch:
    """Index each endpoint once; keep a shared membership per authored destination."""

    def __init__(self, library: HTMLLibrary, encoder, *, extra_endpoints=(), build_passages=True):
        self.library = library
        self.encoder = encoder
        self.links = {e.id: e for e in library.links}
        self.outgoing = defaultdict(list)
        self.valid = []
        self.endpoint_docs = set()
        blocks = defaultdict(list)
        self.units = []
        for u in library.units.values():
            if u.text and u.kind in {"heading", "prose", "row", "headerRow", "caption", "link"}:
                blocks[u.document].append(u)
                self.units.append(u)
        if not self.units:
            raise ValueError("The HTML directory contains no searchable text")
        self.positions = {u.id: i for i, u in enumerate(self.units)}
        self.windows = [p for doc, units in blocks.items() for p in passages(doc, units)] if build_passages else []
        self.members = {}
        for edge in library.links:
            self.outgoing[edge.source_id].append(edge)
            if edge.status != "resolved" or edge.source_id not in self.positions:
                continue
            group = id(edge.target_ids)
            if group not in self.members:
                self.members[group] = tuple(self.positions[i] for i in edge.target_ids if i in self.positions)
            if self.members[group]:
                self.valid.append((edge, self.positions[edge.source_id], group))
                self.endpoint_docs.update((library.units[edge.source_id].document, edge.target_document))
        self.flat = (
            Hybrid([self.title(p.document) + "\n" + p.text for p in self.windows], encoder) if build_passages else None
        )
        try:
            self.parts = Hybrid([*(self.part_text(u) for u in self.units), *extra_endpoints], encoder)
        except BaseException:
            if self.flat:
                self.flat.db.close()
            raise

    def title(self, doc):
        return self.library.documents[doc].title

    def part_text(self, u):
        refs = (*((u.caption_id,) if u.caption_id else ()), *u.headers)
        return "\n".join([self.title(u.document), *(self.library.units[i].text for i in refs), u.text])

    def close(self):
        if self.flat:
            self.flat.db.close()
        self.parts.db.close()

    def pair(self, scores, hot, guarded, document, allowed_destinations=None):
        order = np.argsort(-scores, kind="stable")
        rank = np.empty_like(order)
        rank[order] = np.arange(1, len(order) + 1)
        best_target = {}
        selected = None
        priority = None
        for edge, origin, group in self.valid:
            source = self.units[origin]
            if document and source.document != document:
                continue
            if allowed_destinations is not None and not {source.document,edge.target_document} <= allowed_destinations:
                continue
            if guarded and (rank[origin] > 32 or not hot.intersection((source.document, edge.target_document))):
                continue
            if group not in best_target:
                best_target[group] = sorted(self.members[group], key=lambda i: scores[i], reverse=True)[:2]
            target = next((i for i in best_target[group] if i != origin), None)
            if target is None:
                continue
            if guarded and (max(rank[origin], rank[target]) > 32 or min(rank[origin], rank[target]) > 3):
                continue
            total = scores[origin] + scores[target]
            if priority is None or total > priority:
                selected = (edge, self.units[target])
                priority = total
        return selected

    def _cite(self, unit, start, end):
        return dict(
            id=unit.id,
            document=unit.document,
            lines=[unit.start_line, unit.end_line],
            bytes=[unit.start_byte, unit.end_byte],
            slice=[start, end],
            text=unit.text[start:end],
        )

    def search(self, query, mode="guarded", max_tokens=900, document=None):
        if self.flat is None:
            raise ValueError("Use the mixed library's common passage search")
        if not isinstance(query, str) or not query.strip() or len(query) > 2500:
            raise ValueError("Query must contain 1–2500 characters")
        if (
            mode not in ("guarded", "passage", "nearby", "linked", "parts")
            or type(max_tokens) is not int
            or not 160 <= max_tokens <= 5500
        ):
            raise ValueError("Expected a supported mode and token budget between 160 and 5500")
        if document is not None and document not in self.library.documents:
            raise ValueError("Unknown HTML document")
        vec = self.encoder.encode([query], cache=False)[0]
        flat_scores = self.flat.scores(query, vec)
        order = [
            j
            for j in np.argsort(-flat_scores, kind="stable")
            if document is None or self.windows[j].document == document
        ]
        hot = {self.windows[j].document for j in order[:3]}
        packet = dict(route="passage", evidence=[], links=[])
        checked = set()
        intervals = defaultdict(list)

        def verify(doc):
            if doc not in checked:
                self.library._current(self.library.documents[doc])
                checked.add(doc)

        # The count field itself participates in the budget; a five-digit placeholder is conservative.
        def fits(evidence, links, route):
            return tokens(compact(dict(route=route, evidence=evidence, links=links, tokens=5500))) <= max_tokens - 1

        def group(row, target, edge):
            refs = list(
                dict.fromkeys([*((row.caption_id,) if row.caption_id else ()), *row.headers, row.id, target.id])
            )
            units = [self.library.units[i] for i in refs]
            link = dict(id=edge.id, source=row.id, target=target.id, href=edge.href)
            for cap in (360, 180, 92, 48, 24, 12):
                evidence = [self._cite(u, 0, len(bounded_prefix(u.text, cap))) for u in units]
                if fits(evidence, [link], "linked"):
                    for u, c in zip(units, evidence, strict=True):
                        verify(u.document)
                        intervals[u.id].append(tuple(c["slice"]))
                    packet.update(route="linked", evidence=evidence, links=[link])
                    return

        part_scores = None
        if mode in ("parts", "linked") or (mode == "guarded" and hot & self.endpoint_docs):
            part_scores = self.parts.scores(query, vec)
        if mode in ("linked", "guarded") and part_scores is not None:
            pair = self.pair(part_scores, hot, mode == "guarded", document)
            if pair:
                edge, target = pair
                group(self.library.units[edge.source_id], target, edge)

        def append(ex):
            u = self.library.units[ex.unit_id]
            remains = [(ex.start, ex.end)]
            for lo, hi in intervals[u.id]:
                remains = [part for a, b in remains for part in ((a, min(b, lo)), (max(a, hi), b)) if part[0] < part[1]]
            for a, b in remains:
                if not u.text[a:b].strip():
                    continue
                card = self._cite(u, a, b)

                def acceptable(candidate):
                    return fits([*packet["evidence"], candidate], packet["links"], packet["route"])

                if not acceptable(card):
                    lo, hi = a, b
                    while lo < hi:
                        mid = (lo + hi + 1) // 2
                        if acceptable(self._cite(u, a, mid)):
                            lo = mid
                        else:
                            hi = mid - 1
                    if not u.text[a:lo].strip():
                        return False
                    b = lo
                    card = self._cite(u, a, b)
                verify(u.document)
                packet["evidence"].append(card)
                intervals[u.id].append((a, b))
                if b < ex.end and not acceptable(self._cite(u, b, b)):
                    return False
            return True

        def ranked_excerpts():
            if mode == "parts":
                packet["route"] = "parts"
                for idx in np.argsort(-part_scores, kind="stable"):
                    if idx >= len(self.units):
                        continue
                    unit = self.units[idx]
                    if document is None or unit.document == document:
                        yield Excerpt(unit.id, 0, len(unit.text))
                return
            if mode == "nearby":
                packet["route"] = "nearby"
            for j in order[:180]:
                yield from self.windows[j].parts
                if mode == "nearby":
                    choices = [
                        k
                        for k in (j - 1, j + 1)
                        if 0 <= k < len(self.windows) and self.windows[k].document == self.windows[j].document
                    ]
                    if choices:
                        yield from self.windows[max(choices, key=lambda k: flat_scores[k])].parts

        for item in ranked_excerpts():
            if not append(item):
                break
        packet["tokens"] = 0
        for _ in range(3):
            count = tokens(compact(packet))
            if count == packet["tokens"]:
                break
            packet["tokens"] = count
        assert tokens(compact(packet)) == packet["tokens"] <= max_tokens
        return packet
