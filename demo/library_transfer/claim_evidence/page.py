"""Project original FEVEROUS page objects into one shared text and source-addressed units."""

import re
from bisect import bisect_right
from itertools import groupby
from dataclasses import dataclass

# A visible label can itself contain IPA brackets. The dump also sometimes splits a
# complete link over two consecutive sentence elements, including inside a display label.
LINK = re.compile(r"\[\[((?:(?!\[\[|\]\]).)+?)\]\]", re.DOTALL)


def render_run(values):
    """Project wikilinks even across sentence boundaries while retaining separate source IDs."""
    text = "\n".join(values)
    matches = list(LINK.finditer(text))
    ends = [m.end() for m in matches]
    result = []
    start = 0
    for value in values:
        end = start + len(value)
        pieces, targets = [], []
        cursor = start
        index = bisect_right(ends, start)
        while index < len(matches) and (match := matches[index]).start() < end:
            index += 1
            pieces.append(text[cursor:max(cursor, match.start())])
            target, bar, _ = match[1].partition("|")
            label = match.start(1) + len(target) + len(bar) if bar else match.start(1)
            left, right = max(start, label), min(end, match.end(1))
            if left < right:
                shown = text[left:right]
                pieces.append(shown if bar else shown.replace("_", " "))
            if target and target not in targets:
                targets.append(target.replace("\n", " "))
            cursor = min(end, match.end())
        pieces.append(text[cursor:end])
        result.append(("".join(pieces), targets))
        start = end + 1
    return result


def visible(raw):
    return render_run([raw])[0]


def level_path(path, level, ident):
    while path and path[-1][0] >= level:
        path.pop()
    path.append((level, ident))


@dataclass(frozen=True)
class Cell:
    ident: str
    top: int
    left: int
    right: int
    bottom: int
    header: bool
    populated: bool


def grid(rows):
    """Place cells in free physical columns, honoring rows occupied by earlier spans."""
    physical = [dict() for _ in rows]
    starts = [[] for _ in rows]
    for y, row in enumerate(rows):
        x = 0
        for source in row:
            # HTML treats a zero rowspan as extending through the remaining row group.
            h = int(source.get("row_span") or 1)
            bottom = len(rows) if h == 0 else min(len(rows), y + max(1, h))
            w = max(1, min(1000, int(source.get("column_span") or 1)))
            while any(col in physical[y] for col in range(x, x + w)):
                x += 1
            cell = Cell(source["id"], y, x, x + w, bottom, source["is_header"], bool(source["value"].strip()))
            starts[y].append((cell, source))
            for covered in physical[y:bottom]:
                for col in range(x, x + w):
                    covered[col] = cell
            x += w
    return physical, starts


def row_labels(ordered, cell, has_column_headers):
    preceding = [item for item in ordered if item.right <= cell.left and item.populated]
    labels = []
    for other in reversed(preceding):
        if other.header:
            labels.append(other.ident)
        elif labels:
            break
    if labels:
        return labels[::-1]
    # A table with declared column headers often uses an ordinary first column for row identity.
    if has_column_headers and preceding and preceding[0].left == 0:
        return [preceding[0].ident]
    return []


class Projection:
    def __init__(self):
        self.parts = []
        self.length = 0
        self.elements = {}
        self.units = []
        self.targets = {}

    def append(self, ident, raw, kind, separator="\n", rendered=None):
        if ident in self.elements:
            raise ValueError(f"duplicate publisher element id {ident}")
        value, links = visible(raw) if rendered is None else rendered
        if self.parts:
            self.parts.append(separator)
            self.length += len(separator)
        start = self.length
        self.parts.append(value)
        self.length += len(value)
        self.elements[ident] = {"start": start, "end": self.length, "kind": kind}
        self.targets[ident] = links

    def unit(self, ident, context):
        self.units.append({
            "body": [ident], "context": list(dict.fromkeys(item for item in context if item != ident)),
            "kind": self.elements[ident]["kind"], "links": self.targets[ident],
        })

    def table(self, ident, source, parents):
        parents = list(parents)
        if "caption" in source and source["caption"] is not None:
            caption = "table_caption_" + ident.removeprefix("table_")
            self.append(caption, source["caption"], "table_caption")
            if source["caption"].strip():
                self.unit(caption, parents)
                parents.append(caption)
        physical, starts = grid(source["table"])
        columns = {}
        previous_band = False
        for y, start in enumerate(starts):
            present = sorted(set(physical[y].values()), key=lambda cell: cell.left)
            meaningful = [c for c, _ in start if c.populated]
            header_band = bool(meaningful) and all(c.header for c in meaningful)
            for i, (cell, original) in enumerate(start):
                kind = "header_cell" if cell.header else "cell"
                self.append(cell.ident, original["value"], kind, "\t" if i else "\n")
                if not cell.populated:
                    continue
                upper = [h.ident for x in range(cell.left, cell.right) for h in columns.get(x, ())]
                left = [] if header_band else row_labels(present, cell, bool(upper))
                self.unit(cell.ident, [*parents, *upper, *left])
            if header_band:
                for cell, _ in start:
                    if not cell.populated or not cell.header:
                        continue
                    for x in range(cell.left, cell.right):
                        stack = columns.setdefault(x, [])
                        # A later header band replaces equally specific or narrower predecessors.
                        if not previous_band:
                            stack[:] = [h for h in stack if h.right - h.left > cell.right - cell.left]
                        stack.append(cell)
            if meaningful:
                previous_band = header_band


def build(page):
    """Return canonical visible text and half-open Unicode character ranges per original ID.

    Search units lead with a single body; context references the title, nested sections,
    list parents, caption and physical row/column labels as applicable. Links are explicit
    targets from the unit's own original content. Ambiguous first non-header columns are
    retained as row context only in a table with applicable declared column headers.
    """
    doc = Projection()
    doc.append("title", page["title"], "title")
    sections = []
    sentence_values = {}
    for is_sentence, group in groupby(page["order"], key=lambda key: key.startswith("sentence_")):
        if is_sentence:
            ids = list(group)
            sentence_values.update(zip(ids, render_run([page[k] for k in ids]), strict=True))
    for ident in page["order"]:
        source = page[ident]
        parents = ["title", *(key for _, key in sections)]
        kind = ident.split("_", 1)[0]
        if kind == "section":
            doc.append(ident, source["value"], "section")
            level_path(sections, int(source["level"]), ident)
        elif kind == "sentence":
            doc.append(ident, source, kind, rendered=sentence_values[ident])
            doc.unit(ident, parents)
        elif kind == "table":
            doc.table(ident, source, parents)
        elif kind == "list":
            ancestors = []
            for item in source["list"]:
                key = item["id"]
                level_path(ancestors, int(item["level"]), key)
                doc.append(key, item["value"], "item")
                doc.unit(key, [*parents, *(k for _, k in ancestors[:-1])])
        else:
            raise ValueError(f"unknown publisher page element {ident}")
    return {"title": page["title"], "text": "".join(doc.parts), "elements": doc.elements, "units": doc.units}
