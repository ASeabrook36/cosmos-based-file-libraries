"""Question-only table views and a shared conservative arithmetic reader for visible financial cells."""

import re

import numpy as np
from numeric_table_opportunity import amount, heading_count, source_grid

from demo.library_transfer.reader.engine import Hybrid, tokens

YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
STOP = set(
    "the in of to from by for as an a and and at end ended fiscal year years what was is were are much how".split()
)


def terms(text):
    return {w.rstrip("s") for w in re.findall(r"[a-z][a-z]+", text.lower()) if w not in STOP}


class Table:
    def __init__(self, original, document, encoder):
        self.grid, self.spans, self.lines = source_grid(original)
        self.name = document
        self.nhead = heading_count(self.grid)
        if self.nhead is None:
            raise ValueError("Could not identify body rows")
        self.columns = range(1, max(map(len, self.grid)))
        self.body = list(range(self.nhead, len(self.grid)))
        previous = ""
        descriptors = []
        for i in self.body:
            row = self.grid[i]
            if row and row[0] and not any(amount(v) is not None for v in row[1:]):
                previous = row[0]
            descriptors.append(" ".join([previous, *row]))
        self.index = Hybrid(descriptors, encoder)
        self.encoder = encoder

    def year_columns(self, question):
        years = set(YEAR.findall(question))
        if len(years) < 2:
            return list(self.columns)
        mapped = {y: set() for y in years}
        for r in range(self.nhead):
            for c, text in enumerate(self.grid[r][1:], start=1):
                for y in years & set(YEAR.findall(text)):
                    mapped[y].add(c)
        if all(mapped.values()):
            return sorted(set.union(*mapped.values()))
        return list(self.columns)

    def rank(self, question):
        scores = self.index.scores(question, self.encoder.encode([question], cache=False)[0])
        return [self.body[i] for i in np.argsort(-scores, kind="stable")]

    def packet(self, question, order, cap, mode):
        cols = [0] + (self.year_columns(question) if mode == "typed_cells" else list(self.columns))
        note = f"[{self.name}, original rows; columns " + ",".join(str(c + 1) for c in cols) + "]"
        lines = [note]
        shown = set()
        for r in [*range(self.nhead), *order]:
            cells = {c: self.grid[r][c] for c in cols if c < len(self.grid[r])}
            line = f"R{r + 1} | " + " | ".join(cells.get(c, "") for c in cols)
            source_values = [(c, text) for c, text in enumerate(self.grid[r]) if text]
            if r < self.nhead and len(source_values) == 1 and source_values[0][0] not in cells:
                c, value = source_values[0]
                cells[c] = value
                line += f" [C{c + 1}: {value}]"
            if tokens("\n".join([*lines, line])) <= cap:
                lines.append(line)
                shown.update((r, c) for c, text in cells.items() if text)
        return shown, "\n".join(lines)

    def solve(self, question, shown):
        # All arms receive exactly this same cell interpreter and Decimal arithmetic. The reader may use
        # only visible cells when choosing a row label, year and both numbers.
        years = list(dict.fromkeys(YEAR.findall(question)))
        if len(years) != 2 or re.search(r"(percent(?:age)? (?:change|increase|decrease)|growth rate)", question, re.I):
            return None
        by_year = {
            y: {c for r, c in shown if r < self.nhead and c > 0 and y in YEAR.findall(self.grid[r][c])} for y in years
        }
        if any(len(v) != 1 for v in by_year.values()):
            return None
        q = question.lower()
        if re.search(r"\b(change|increase|decrease|grew|growth|fell|rose|decline|drop)\b", q):
            first, second = sorted(years, reverse=True)
        elif re.search(r"\b(difference|more|less|higher|lower)\b", q):
            first, second = years
        else:
            return None
        c1, c2 = next(iter(by_year[first])), next(iter(by_year[second]))
        if c1 == c2:
            return None
        candidates = []
        qterms = terms(q)
        for r in self.body:
            if not {(r, 0), (r, c1), (r, c2)} <= shown:
                continue
            label = terms(self.grid[r][0])
            a, b = amount(self.grid[r][c1]), amount(self.grid[r][c2])
            if not label or a is None or b is None:
                continue
            overlap = label & qterms
            if overlap:
                candidates.append((len(overlap) / len(label), len(overlap), r, a - b))
        if not candidates:
            return None
        candidates.sort(reverse=True)
        if len(candidates) > 1 and candidates[0][:2] == candidates[1][:2]:
            return None
        _, _, r, value = candidates[0]
        if re.search(r"how much (?:did|was).*?(?:decreas|declin|drop)|amount of (?:the )?(?:decrease|decline)", q):
            value = abs(value)
        return dict(value=str(value), cells=[[r, c1], [r, c2]])

    def close(self):
        self.index.db.close()
