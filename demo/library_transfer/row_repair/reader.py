"""Keep one verified pair of original header and data lines together inside a capped source response."""

from dataclasses import dataclass

from demo.library_transfer.claim_evidence import page, reader
from demo.library_transfer.reader.engine import terms


@dataclass(frozen=True)
class Lines:
    table: str
    row: int
    header: tuple[int, int]
    fields: tuple[int, int]


class Addresses:
    def __init__(self, raw, projection):
        self.cells = {}
        self.rows = []
        self.rejected = 0
        text = projection["text"]
        for name in raw["order"]:
            if not name.startswith("table_"):
                continue
            physical, starts = page.grid(raw[name]["table"])
            header = None
            for y, current in enumerate(starts):
                positions = [c for c, _ in current]
                flat = len(positions) >= 2 and len(physical[y]) == len(positions) and all(
                    c.left == j and c.right == j+1 and c.top == y and c.bottom == y+1
                    for j, c in enumerate(positions)
                )
                elements = [projection["elements"][c.ident] for c in positions]
                values = [text[e["start"]:e["end"]] for e in elements]
                flat = flat and all("\n" not in value and "\t" not in value for value in values)
                interval = (elements[0]["start"], elements[-1]["end"]) if elements else None
                if flat and text[interval[0]:interval[1]] != "\t".join(values):
                    raise ValueError("Original source offsets do not reproduce the literal cell separators")
                if positions and all(c.header for c in positions):
                    names = [v.strip().casefold() for v in values]
                    header = (len(values), interval) if flat and all(names) and len(set(names)) == len(names) else None
                elif flat and header and header[0] == len(positions) and any(v.strip() for v in values):
                    line = Lines(name, y, header[1], interval)
                    self.rows.append(line)
                    for c, v in zip(positions, values, strict=True):
                        if v.strip() and not c.header:
                            self.cells[c.ident] = line
                else:
                    self.rejected += 1


def contains(ranges, d, span):
    return any(doc == d and a <= span[0] <= span[1] <= b for doc, a, b in ranges)


def repaired(index, guides, query, candidates, order425, neighbor_order, base, cap):
    terms_in_query = set(terms(query))
    front = set()
    for pos in order425:
        front.add(index.windows[425][pos].doc)
        if len(front) == 4:
            break
    for pos in candidates[:3]:
        d, key, _ = index.units[pos]
        row = guides[d].cells.get(key)
        if row is None or d not in front:
            continue
        source = index.pages[d]["text"]
        if len(terms_in_query.intersection(terms(source[slice(*row.fields)]))) < 2:
            continue
        trace = dict(doc=d, body=key, table=row.table, row=row.row, header=row.header, fields=row.fields)
        if any(contains(b, d, row.header) and contains(b, d, row.fields) for b in base.blocks):
            return base, dict(**trace, reason="already intact")
        packet = reader.Packet(index.pages)
        if not packet.add([reader.Span(d, *row.header), reader.Span(d, *row.fields)], cap // 2):
            return base, dict(**trace, reason="row and header exceed reservation")
        index.fill(packet, 425, neighbor_order, cap)
        return packet, dict(**trace, reason="added intact row")
    return base, dict(reason="no qualifying original grid hit")
