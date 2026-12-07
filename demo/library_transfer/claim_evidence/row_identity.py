"""Query-blind, source-addressed row identities with equally priced, other-row controls."""

import re
from dataclasses import dataclass
from itertools import combinations

from demo.library_transfer.reader.engine import tokens

from . import page, reader


@dataclass(frozen=True)
class Field:
    cell: page.Cell
    text: str
    cost: int
    linked: bool
    header: str | None


class RowIndex:
    def __init__(self, original, projection):
        assert original["title"] == projection["title"]
        self.projected = projection
        self.tables = {}
        self.location = {}
        by_body = {u["body"][0]: u for u in projection["units"]}
        for ident in original["order"]:
            if not ident.startswith("table_"):
                continue
            physical, starts = page.grid(original[ident]["table"])
            positions = {c.ident: c for group in starts for c, _ in group}
            fields = {}
            for row in starts:
                for c, _ in row:
                    if not c.populated or c.header:
                        continue
                    self.location[c.ident] = (ident, c.top, c.left)
                    if c.left >= 4:
                        continue
                    value = self.value(c.ident)
                    cost = tokens(value)
                    if not self.eligible(value, cost):
                        continue
                    unit = by_body[c.ident]
                    above = [
                        k for k in unit["context"] if k in positions and positions[k].header
                        and positions[k].top < c.top and positions[k].left <= c.left < positions[k].right
                    ]
                    fields[c.ident] = Field(c, value, cost, bool(unit["links"]), above[-1] if above else None)
            self.tables[ident] = [
                {x: fields[c.ident] for x, c in cells.items() if c.ident in fields and x == c.left}
                for cells in physical
            ]

    @staticmethod
    def eligible(text, cost):
        text = text.strip()
        has_name = any(c.isalpha() for c in text) or re.fullmatch(r"(?:1[0-9]{3}|20[0-9]{2})(?:[–/-][0-9]{2,4})?", text)
        return bool(0 < cost <= 16 and has_name and text.casefold() not in {"yes", "no", "n/a", "na", "unknown", "none"})

    def value(self, ident):
        elem = self.projected["elements"][ident]
        return self.projected["text"][elem["start"]:elem["end"]]

    def options(self, body, protected):
        """Yield a genuine and matched displaced list of original IDs, in priority order."""
        if body not in self.location:
            return
        tab, y, left = self.location[body]
        rows = self.tables[tab]
        if len(rows) < 2:
            return
        fields = [f for x, f in rows[y].items() if f.cell.right <= left and f.cell.ident not in protected]
        fields.sort(key=lambda f: (not f.linked, -f.cell.left))
        for n in (2, 1):
            for group in combinations(fields, n):
                original = sorted(group, key=lambda f: f.cell.left)
                for step in range(len(rows)):
                    yy = (y + max(1, len(rows) // 2) + step) % len(rows)
                    if yy == y:
                        continue
                    donors = [rows[yy].get(f.cell.left) for f in original]
                    if any(
                        d is None or d.cell.ident in protected or d.cell.ident == f.cell.ident
                        or d.text.strip().casefold() == f.text.strip().casefold()
                        or d.cost != f.cost or d.header != f.header
                        for f, d in zip(original, donors, strict=True)
                    ):
                        continue
                    true, shifted = [], []
                    for f, d in zip(original, donors, strict=True):
                        if f.header and f.header not in protected and f.header not in true:
                            true.append(f.header)
                            shifted.append(f.header)
                        true.append(f.cell.ident)
                        shifted.append(d.cell.ident)
                    lengths = [tokens("\n".join(self.value(k) for k in ids)) for ids in (true, shifted)]
                    if lengths[0] == lengths[1] and lengths[0] <= 32:
                        yield {"body": body, "true": true, "shifted": shifted, "tokens": lengths[0],
                               "fieldIds": [f.cell.ident for f in original], "otherRow": yy, "row": y}


def seed_blocks(index, candidates, cap):
    """Reproduce the original selection loop including whole original block admission."""
    base = reader.Packet(index.pages)
    body_ids = []
    for i in candidates:
        if len(base.parts) == 3:
            break
        d, k, ctx = index.units[i]
        if not list(reader.gaps(index.span(d, k), base.seen[d])):
            continue
        if base.add([index.span(d, e) for e in (*ctx, k)], cap // 2):
            body_ids.append((d, k, ctx))
    assert len(base.blocks) == len(body_ids)
    return base, body_ids


def row_packets(index, row_indices, order190, governing_candidates, cap):
    """Return two frozen-rank packets and the source receipts for their matched additions."""
    base, identified = seed_blocks(index, governing_candidates, cap)
    protected = {}
    for d, k, ctx in identified:
        protected.setdefault(d, set()).update((*ctx, k))
    additions = [{}, {}]

    def render(arm):
        pkt = reader.Packet(index.pages)
        for j, block in enumerate(base.blocks):
            d = identified[j][0]
            addresses = [reader.Span(*r) for r in block]
            extra = [index.span(d, ident) for ident in additions[arm].get(j, ())]
            assert pkt.add([*addresses[:-1], *extra, addresses[-1]], cap)
        return pkt

    trace = []
    for j, (d, k, _) in enumerate(identified):
        item = {"document": d, "body": k, "kind": index.pages[d]["elements"][k]["kind"],
                "reason": "not an ordinary table cell"}
        if item["kind"] == "cell":
            item["reason"] = "no eligible exact-price donor"
            for proposal in row_indices[d].options(k, protected[d]):
                additions[0][j], additions[1][j] = proposal["true"], proposal["shifted"]
                actual, placebo = render(0), render(1)
                if actual.used == placebo.used and actual.used <= base.used + min(cap // 5, 64):
                    item.update(reason="matched", **proposal)
                    protected[d].update((*proposal["true"], *proposal["shifted"]))
                    break
                del additions[0][j], additions[1][j]
                item["reason"] = "matched row could not fit at identical rendered cost"
        trace.append(item)
    outputs = {"rowIdentity": render(0), "rowDisplaced": render(1)}
    assert outputs["rowIdentity"].used == outputs["rowDisplaced"].used
    seed_cost = outputs["rowIdentity"].used
    for packet in outputs.values():
        index.fill(packet, 190, order190, cap)
        assert packet.used <= cap
    return outputs, {"baseSeedCost": base.used, "expandedSeedCost": seed_cost, "seeds": trace}
