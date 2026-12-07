"""Map original text ranges to reading operations whose source structure can be checked at ingestion."""

import hashlib
import re
from dataclasses import dataclass
from types import SimpleNamespace

from demo.library_transfer.citations import TableCitations
from demo.library_transfer.reader.engine import HEADING, TOK, tokens

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


@dataclass(frozen=True)
class Region:
    kind: str
    start: int
    end: int
    handle: str
    title: str = ""
    headers: tuple = ()


def structure_lines(lines):
    fence = None
    visible = []
    for line in lines:
        match = FENCE.match(line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = None
            visible.append("")
        elif match:
            fence = match[1]
            visible.append("")
        elif line.startswith(("    ", "\t")):
            visible.append("")
        else:
            visible.append(line)
    return visible


class SourceMap:
    """One immutable source revision. Line numbers are one-based and inclusive."""

    def __init__(self, document, text, *, revision=None):
        self.document = document
        self.revision = revision or hashlib.sha256(text.encode()).hexdigest()
        self.lines = text.splitlines()
        self.regions = {}
        self.sections = []
        self.tables = []
        if not self.lines:
            return
        self.nearby = self._add("nearby", 1, len(self.lines))
        visible = structure_lines(self.lines)
        headings = [(n, len(m[1]), m[2]) for n, line in enumerate(visible, 1) if (m := HEADING.match(line))]
        for i, (start, depth, title) in enumerate(headings):
            end = next((n - 1 for n, d, _ in headings[i + 1 :] if d <= depth), len(self.lines))
            if len(headings) == 1 and not any(line.strip() for line in self.lines[: start - 1]):
                continue
            if any(line.strip() for line in self.lines[start:end]):
                self.sections.append(self._add("section", start, end, title))
        src = SimpleNamespace(lines={document: visible}, digests={document: self.revision})
        groups = {}
        for _, (_, _, headers, row) in TableCitations(src).targets.items():
            groups.setdefault(headers, []).append(row)
        for headers, rows in groups.items():
            assert sorted(rows) == list(range(min(rows), max(rows) + 1))
            self.tables.append(self._add("table", headers[0], max(rows), headers=headers))

    def _add(self, kind, start, end, title="", headers=()):
        identity = f"{self.document}\0{self.revision}\0{kind}\0{start}\0{end}"
        handle = hashlib.sha256(identity.encode()).hexdigest()[:24]
        r = Region(kind, start, end, handle, title, headers)
        self.regions[handle] = r
        return r

    def offers(self, start_line, end_line):
        if not 1 <= start_line <= end_line <= len(self.lines):
            raise ValueError("Hit outside source")
        mid = (start_line + end_line) // 2
        choices = [(self.nearby, mid)]
        sections = [r for r in self.sections if r.start <= mid <= r.end]
        if sections:
            choices.append((min(sections, key=lambda r: (r.end - r.start, -r.start)), mid))
        tables = [r for r in self.tables if start_line <= r.end and end_line >= r.start]
        for r in tables:
            # A verified Markdown header and its separator occupy two lines.
            row = min(max(mid, r.headers[-1] + 2), r.end)
            choices.append((r, row))
        result = []
        for r, line in choices:
            entry = dict(kind=r.kind, handle=r.handle, startLine=r.start, endLine=r.end, anchorLine=line)
            if r.title:
                entry["heading"] = r.title
            if r.kind == "table":
                entry["headerLines"] = list(r.headers)
            result.append(entry)
        return result

    def _card(self, first, last, text):
        return f"[{self.document}:L{first}-L{last}]\n{text}"

    def _response(self, text, spans, *, end_char=None, budget_needed=None):
        sources = []
        for first, last in spans:
            value = "\n".join(self.lines[first - 1 : last])
            if end_char is not None:
                value = value[:end_char]
            sources.append(
                dict(
                    document=self.document,
                    start_line=first,
                    end_line=last,
                    start_char=0,
                    end_char=len(value.split("\n")[-1]),
                    text=value,
                    source_sha256=self.revision,
                )
            )
        count = tokens(text)
        result = dict(
            evidence=text,
            evidenceTokens=count,
            ranges=spans,
            revision=self.revision,
            text=text,
            tokens=count,
            sources=sources,
        )
        if end_char is not None:
            result["endChar"] = end_char
        if budget_needed is not None:
            result["budgetNeeded"] = budget_needed
        return result

    def open(self, handle, anchor_line, max_tokens):
        region = self.regions.get(handle)
        if region is None or not (region.start <= anchor_line <= region.end):
            raise ValueError("Source handle and anchor do not match")
        if type(max_tokens) is not int or not 48 <= max_tokens <= 6000:
            raise ValueError("Expected 48 to 6,000 evidence tokens")
        if region.kind == "table":
            if anchor_line < region.headers[-1] + 2:
                raise ValueError("Select an original data row")
            nums = (*region.headers, anchor_line)
            spans = [(n, n) for n in nums]
            text = "\n\n".join(self._card(n, n, self.lines[n - 1]) for n in nums)
            if tokens(text) > max_tokens:
                return self._response("", [], budget_needed=tokens(text))
        else:
            left, right = region.start, region.end
            if region.kind == "nearby":
                left, right = max(left, anchor_line - 3), min(right, anchor_line + 3)

            def excerpt(radius):
                a = max(left, anchor_line - radius)
                b = min(right, anchor_line + radius)
                return a, b, self._card(a, b, "\n".join(self.lines[a - 1 : b]))

            max_radius = max(right - anchor_line, anchor_line - left)
            low, high = 0, max_radius
            best = excerpt(0)
            while low <= high:
                radius = (low + high) // 2
                cand = excerpt(radius)
                if tokens(cand[2]) <= max_tokens:
                    best = cand
                    low = radius + 1
                else:
                    high = radius - 1
            left, right, text = best
            spans = [(left, right)]
            if tokens(text) > max_tokens:
                # A single long line may exceed the budget. Keep a literal prefix and audit the character bound.
                line = self.lines[left - 1]
                _, offsets = TOK.decode_with_offsets(TOK.encode_ordinary(line))
                upper = max(0, max_tokens - tokens(self._card(left, right, "")) - 2)
                end = offsets[min(upper, len(offsets) - 1)]
                text = self._card(left, right, line[:end])
                if not end or tokens(text) > max_tokens:
                    return self._response("", [], budget_needed=tokens(self._card(left, right, line[:1])))
                return self._response(text, spans, end_char=end)
        return self._response(text, spans)
