"""Source-only adapter for the verified original-grid row reader in the local the library MCP demo."""

import hashlib
import re
from decimal import Decimal

import numpy as np

from demo.library_transfer.reader.engine import Hybrid, tokens


def _quantity(text):
    clean = text.replace("−", "-").replace(",", "").strip()
    clean = re.sub(r"^[£$€]\s*", "", clean)
    if clean.startswith("(") and clean.endswith(")"):
        clean = "-" + clean[1:-1].strip()
    if re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)%?", clean):
        return Decimal(clean.removesuffix("%"))
    return None


def _first_body(grid):
    for i, row in enumerate(grid):
        if row[0] and _quantity(row[0]) is None:
            numbers = (_quantity(s) for s in row[1:])
            if any(v is not None and not 1900 <= v <= 2100 for v in numbers):
                return i
    return None


def _cells(line):
    """Return literal cell slices, keeping escaped pipes and pipes inside inline code intact."""
    if not line.strip() or line.startswith(("    ", "\t")):
        return []
    pipes = []
    code = 0
    i = 0
    while i < len(line):
        if line[i] == "\\" and not code:
            i += 2
        elif line[i] == "`":
            j = i + 1
            while j < len(line) and line[j] == "`":
                j += 1
            width = j - i
            if not code or width == code:
                code = 0 if code else width
            i = j
        else:
            if line[i] == "|" and not code:
                pipes.append(i)
            i += 1
    if code or not pipes:
        return []
    spans = list(zip([-1, *pipes], [*pipes, len(line)], strict=True))
    if not line[: pipes[0]].strip():
        spans = spans[1:]
    if not line[pipes[-1] + 1 :].strip():
        spans = spans[:-1]
    cells = []
    for left, right in spans:
        begin = left + 1
        raw = line[begin:right]
        text = raw.strip()
        start = begin + len(raw) - len(raw.lstrip())
        cells.append((text, start, start + len(text)))
    return cells


def _divider(cells):
    return len(cells) > 1 and all(re.fullmatch(r":?-{3,}:?", text) for text, _, _ in cells)


def _projection(lines):
    first = next((i for i, s in enumerate(lines) if s.strip()), len(lines))
    if first < len(lines) and lines[first].startswith("# "):
        first = next((i for i in range(first + 1, len(lines)) if lines[i].strip()), len(lines))
    if first + 1 >= len(lines):
        return None
    heading = _cells(lines[first])
    second = _cells(lines[first + 1])
    declared = len(heading) > 1 and len(heading) == len(second) and _divider(second)
    canonical = first == 1 and lines[0].startswith("# ") and lines[first].startswith("| ")
    if not declared and not canonical:
        return None
    rows = []
    source_lines = []
    i = first
    while i < len(lines):
        if declared and i == first + 1:
            i += 1
            continue
        cells = _cells(lines[i])
        if len(cells) < 2:
            break
        if not declared and not (lines[i].startswith("| ") and lines[i].endswith(" |")):
            break
        if _divider(cells) or (declared and len(cells) != len(heading)):
            return None
        rows.append(cells)
        source_lines.append(i + 1)
        i += 1
    if not rows:
        return None
    tail = lines[i:]
    if any(s.lstrip().startswith("|") or _divider(_cells(s)) for s in tail):
        return None
    return rows, source_lines, (first + 2 if declared else None), any(s.strip() for s in tail)


class VerifiedTableRows:
    """One recognized title + original grid. Querying always requires the indexed source revision."""

    @classmethod
    def try_build(cls, engine, document, *, allow_trailing_prose=False):
        if document not in engine.lines:
            return None
        lines = engine.lines[document]
        projection = _projection(lines)
        if projection is None:
            return None
        rows, line_numbers, divider, prose = projection
        grid = [[v[0] for v in row] for row in rows]
        if prose and not allow_trailing_prose:
            return None
        nhead = _first_body(grid)
        if divider is not None:
            rest = _first_body(grid[1:])
            if rest is None:
                rest = next(
                    (i for i, row in enumerate(grid[1:]) if row[0] and any(_quantity(s) is not None for s in row[1:])),
                    None,
                )
            nhead = None if rest is None else rest + 1
        if not nhead:
            return None
        source = engine.corpus / document
        try:
            data = source.read_bytes()
        except FileNotFoundError as exc:
            raise ValueError("The table source was removed.") from exc
        revision = hashlib.sha256(data).hexdigest()
        if revision != engine.digests[document] or data.decode("utf-8-sig").splitlines() != lines:
            raise ValueError("The table revision differs from the indexed original.")
        return cls(document, source, lines, rows, line_numbers, divider, nhead, prose, revision, engine.encoder)

    def __init__(self, name, path, lines, rows, line_numbers, divider, nhead, prose, revision, encoder):
        self.document = name
        self.path = path
        self.revision = revision
        self.has_trailing_prose = prose
        self.encoder = encoder
        self.grid = grid = [[v[0] for v in row] for row in rows]
        self.nhead = nhead
        self.lines = tuple(lines)
        self.row_line_numbers = tuple(line_numbers)
        self.header_line_numbers = tuple(line_numbers[:nhead])
        self.data_line_numbers = tuple(
            n
            for n, row in zip(line_numbers[nhead:], grid[nhead:], strict=True)
            if any(_quantity(s) is not None for s in row[1:])
        )
        self.declared_divider_line_number = divider
        self.declared_header_line_numbers = (line_numbers[0],) if divider is not None else ()
        self.inferred_header_line_numbers = tuple(
            n for n in self.header_line_numbers if n not in self.declared_header_line_numbers
        )
        start, end = line_numbers[0], line_numbers[-1]
        self.full = f"[{name}:L{start}-L{end}]\n" + "\n".join(lines[start - 1 : end])
        self.full_table_tokens = tokens(self.full)
        self.columns = max(map(len, grid))
        self.spans = {(r, c): (a, b) for r, row in enumerate(rows) for c, (_, a, b) in enumerate(row)}
        assert all(self.lines[line_numbers[r] - 1][a:b] == grid[r][c] for (r, c), (a, b) in self.spans.items())
        desc = []
        group = ""
        for row in grid[nhead:]:
            if row[0] and not any(_quantity(s) is not None for s in row[1:]):
                group = row[0]
            desc.append(" ".join([group, *row]))
        self.index = Hybrid(desc, encoder)

    def _source(self, n, a, b):
        return dict(
            document=self.document,
            start_line=n,
            end_line=n,
            start_char=a,
            end_char=b,
            text=self.lines[n - 1][a:b],
            source_sha256=self.revision,
            citation=f"{self.document}:L{n}",
        )

    def packet(self, query, max_tokens, revision):
        if type(max_tokens) is not int or max_tokens <= 0 or not isinstance(query, str) or not query.strip():
            raise ValueError("Provide a question and positive source-token limit.")
        if revision != self.revision:
            raise ValueError("Stale table revision.")
        try:
            with self.path.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != revision:
                    raise ValueError("The table source changed.")
        except FileNotFoundError as exc:
            raise ValueError("The table source was removed.") from exc
        if self.full_table_tokens <= max_tokens:
            return dict(
                text=self.full,
                tokens=self.full_table_tokens,
                sources=[
                    self._source(n, 0, len(self.lines[n - 1]))
                    for n in range(self.row_line_numbers[0], self.row_line_numbers[-1] + 1)
                ],
            )
        scores = self.index.scores(query, self.encoder.encode([query], cache=False)[0])
        ranked = [self.nhead + int(i) for i in np.argsort(-scores, kind="stable")]
        native_rows = self.declared_divider_line_number is None and self.row_line_numbers[0] == 2
        coordinate = "original rows" if native_rows else "original file lines"
        text = f"[{self.document}, {coordinate}; columns " + ",".join(str(c + 1) for c in range(self.columns)) + "]"
        selected = []
        for r in [*range(self.nhead), *ranked]:
            row = self.grid[r]
            locator = f"R{r + 1}" if native_rows else f"L{self.row_line_numbers[r]}"
            rendered = locator + " | " + " | ".join(row[c] if c < len(row) else "" for c in range(self.columns))
            joined = text + "\n" + rendered
            if tokens(joined) <= max_tokens:
                text = joined
                selected.append(r)
            elif r < self.nhead:
                return dict(text="", tokens=0, sources=[])
        if not any(self.row_line_numbers[r] in self.data_line_numbers for r in selected):
            return dict(text="", tokens=0, sources=[])
        sources = [
            self._source(self.row_line_numbers[r], *self.spans[r, c])
            for r in sorted(selected)
            for c, t in enumerate(self.grid[r])
            if t
        ]
        return dict(text=text, tokens=tokens(text), sources=sources)

    def close(self):
        self.index.db.close()
