"""Rank original OCR text with optional printed row and column context."""

import statistics
import time
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.reader.engine import Hybrid, tokens


@dataclass(frozen=True)
class Cell:
    line: int
    start: int
    end: int
    text: str
    box: tuple

    @property
    def x(self):
        return (self.box[0] + self.box[2]) / 2

    @property
    def y(self):
        return (self.box[1] + self.box[3]) / 2


def bounds(poly):
    if len(poly) != 8:
        raise ValueError("Missing page polygon")
    return min(poly[::2]), min(poly[1::2]), max(poly[::2]), max(poly[1::2])


def merged(boxes):
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def split_cells(line_no, text, original):
    entries = []
    start = 0
    for word in original["words"]:
        w = word["text"]
        j = text.find(w, start)
        if not w or j < 0:
            entries = []
            break
        entries.append((j, j + len(w), bounds(word["bounding_box"])))
        start = j + len(w)
    if not entries or "".join("".join(text[a:b].split()) for a, b, _ in entries) != "".join(text.split()):
        return [Cell(line_no, 0, len(text), text, bounds(original["bounding_box"]))] if text.strip() else []
    height = statistics.median(max(1, box[3] - box[1]) for _, _, box in entries)
    groups = []
    for item in entries:
        if not groups or item[2][0] - groups[-1][-1][2][2] > 1.65 * height:
            groups.append([])
        groups[-1].append(item)
    return [
        Cell(line_no, part[0][0], part[-1][1], text[part[0][0] : part[-1][1]], merged([w[2] for w in part]))
        for part in groups
    ]


class Page:
    def __init__(self, e, doc, meta):
        if e.digests[doc] != meta["revision"]:
            raise ValueError("Stale page coordinates")
        self.e = e
        self.doc = doc
        self.width = meta["width"]
        self.height = meta["height"]
        self.cells = []
        for i, ln in enumerate(meta["lines"], 2):
            self.cells.extend(split_cells(i, e.lines[doc][i - 1], ln))
        if not self.cells:
            raise ValueError("Page has no located OCR")
        self.neighbors = {}
        for i, c in enumerate(self.cells):
            opts = defaultdict(list)
            for j, v in enumerate(self.cells):
                if i == j:
                    continue
                dx = (v.x - c.x) / self.width
                dy = (v.y - c.y) / self.height
                h = max(1, min(c.box[3] - c.box[1], v.box[3] - v.box[1]))
                if abs(v.y - c.y) <= 0.65 * h and abs(dx) < 0.65:
                    opts["left" if dx < 0 else "right"].append((abs(dx) + 2 * abs(dy), j))
                w = max(1, min(c.box[2] - c.box[0], v.box[2] - v.box[0]))
                overlap = max(0, min(c.box[2], v.box[2]) - max(c.box[0], v.box[0])) / w
                if (overlap >= 0.4 or abs(dx) < 0.045) and 0.002 < abs(dy) < 0.18:
                    opts["above" if dy < 0 else "below"].append((abs(dy) + 0.35 * abs(dx), j))
            spatial = [min(opts[k])[1] for k in ("left", "above", "right", "below") if opts[k]]
            serial = [j for j in (i - 1, i + 1, i - 2, i + 2) if 0 <= j < len(self.cells)]
            self.neighbors[i] = spatial, serial
        self.index = Hybrid([c.text for c in self.cells], e.encoder)
        self.related = []
        for which in (0, 1):
            self.related.append(
                Hybrid(
                    [
                        "\n".join([c.text, *[self.cells[j].text for j in self.neighbors[i][which]]])
                        for i, c in enumerate(self.cells)
                    ],
                    e.encoder,
                )
            )
        self.originals = [
            dict(
                document=doc,
                start_line=c.line,
                end_line=c.line,
                start_char=c.start,
                end_char=c.end,
                text=c.text,
                citation=f"{doc}:L{c.line}",
                source_sha256=e.digests[doc],
            )
            for c in self.cells
        ]

    def packet(self, q, mode, cap):
        begin = time.perf_counter()
        vector = self.e.encoder.encode([q], cache=False)[0]
        which = 0 if mode == "layout" else 1
        direct = self.index.scores(q, vector)
        scored = 0.55 * self.related[which].scores(q, vector) + 0.45 * direct
        rank = np.argsort(-scored, kind="stable")
        included = set()
        sources = []
        rendered = []
        used = 0

        def segment(k):
            c = self.cells[k]
            if mode == "layout":
                x = round(100 * c.x / self.width)
                y = round(100 * c.y / self.height)
                return f"[L{c.line} @ {x},{y}] {c.text}"
            return f"[L{c.line}] {c.text}"

        lead = self.doc + (" (printed x,y in percent from top left)" if mode == "layout" else "")
        for i in rank:
            group = [int(i), *self.neighbors[int(i)][which]]
            # Show each original source slice once, with distinct provenance even in repeated rows.
            for k in group:
                if k in included:
                    continue
                card = segment(k)
                candidate = "\n".join([lead, *rendered, card])
                length = tokens(candidate)
                if length > cap:
                    continue
                rendered.append(card)
                sources.append(self.originals[k])
                included.add(k)
                used = length
            if cap - used < 12:
                break
        body = "\n".join([lead, *rendered]) if rendered else ""
        return {
            "text": body,
            "sources": sources,
            "tokens": tokens(body),
            "retrievalMs": 1000 * (time.perf_counter() - begin),
        }

    def close(self):
        self.index.db.close()
        for h in self.related:
            h.db.close()
