"""One small-passage index and two exactly priced views of its read options."""

import bisect
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from demo.library_transfer.hierarchy.reader import Source, Span
from demo.library_transfer.longform.layout import PAGE, title
from demo.library_transfer.reader.engine import TOK, Hybrid, terms, tokens

ARMS = ("windows", "headings")
CAP = 5500
MAX_READ = 5000
LATEX = re.compile(r"^\\(part|chapter|section|subsection|subsubsection)\*?\{([^{}]+)\}")
NAMED = re.compile(r"^(book|part|chapter|title|article|section|appendix|item)\s+(?:\d+[a-z]?|[ivxlcdm]+|[a-z])\b", re.I)
NUMBER = re.compile(r"^(\d+(?:\.\d+){0,4})[.\s]+[A-Za-z]")


@dataclass(frozen=True)
class Head:
    at: int
    depth: int
    title: str


def levels(body):
    lines = body.lines
    frequency = Counter(s.strip().casefold() for s in lines if s.strip())
    result = []
    for i, line in enumerate(lines):
        text = line.strip()
        if not text or len(text) > 150 or PAGE.fullmatch(text) or frequency[text.casefold()] >= 6:
            continue
        depth = None
        if mm := re.match(r"^(#{1,6})\s+(\S.*)", text):
            depth = len(mm[1])
        elif mm := LATEX.match(text):
            depth = {"part": 1, "chapter": 1, "section": 2, "subsection": 3, "subsubsection": 4}[mm[1]]
        elif (mm := NAMED.match(text)) and len(text.split()) <= 15:
            depth = 2 if mm[1].casefold() in {"item", "section"} else 1
        elif (mm := NUMBER.match(text)) and len(text.split()) <= 13:
            depth = 2 + mm[1].count(".")
        elif i + 1 < len(lines) and re.fullmatch(r"\s*(?:={3,}|-{3,})\s*", lines[i + 1]):
            depth = 1 if "=" in lines[i + 1] else 2
        else:
            isolated = (i == 0 or not lines[i - 1].strip()) and (i + 1 == len(lines) or not lines[i + 1].strip())
            if title(text, isolated):
                depth = 2
        if depth is not None:
            result.append(Head(body.starts[i], depth, text))
    return result


def short(text, budget):
    ids = TOK.encode_ordinary(text)
    if len(ids) <= budget:
        return text
    # A token boundary may bisect a UTF-8 glyph.
    return TOK.decode_bytes(ids[:budget]).decode("utf-8", "ignore").strip()


class File:
    def __init__(self, name, text, digest, encoder):
        self.body = Source(name, text)
        self.digest = digest
        self.heads = levels(self.body)
        self.points = [h.at for h in self.heads]
        self.base = self.body.windows(self.body.root, 500)
        self.index = Hybrid([text[s.lo : s.hi] for s in self.base], encoder)

    def close(self):
        self.index.db.close()

    def clean(self, lo, hi):
        src = self.body.text[lo:hi]
        if not src.strip():
            return None
        return Span(self.body.name, lo + len(src) - len(src.lstrip()), hi - len(src) + len(src.rstrip()))

    def view(self, span):
        b = self.body
        first = bisect.bisect_right(b.starts, span.lo)
        last = bisect.bisect_right(b.starts, span.hi - 1)
        original = b.text[span.lo : span.hi]
        text = b.card(span)
        return {
            "text": text,
            "tokens": tokens(text),
            "sources": [
                {
                    "document": b.name,
                    "start_line": first,
                    "end_line": last,
                    "absolute_start": span.lo,
                    "absolute_end": span.hi,
                    "source_sha256": self.digest,
                    "text": original,
                }
            ],
        }

    def window(self, point, allowance, exact=False):
        b = self.body
        at = b.at
        center = bisect.bisect_right(at, point) - 1
        estimate = max(5, allowance - 18)
        maximum = len(at) - 1
        initial = max(
            0, min(maximum - estimate, (center // max(1, estimate // 2)) * max(1, estimate // 2) - estimate // 4)
        )
        best = None
        for shift in (0, -1, 1, -3, 3, -8, 8, -16, 16):
            start = max(0, min(center, initial + shift))
            size = min(maximum - start, max(1, estimate))
            tried = set()
            for _ in range(11):
                if size in tried or size <= 0:
                    break
                tried.add(size)
                end = min(maximum, start + size)
                s = self.clean(at[start], at[end])
                if not s or not s.lo <= point < s.hi:
                    break
                qty = tokens(b.card(s))
                if qty == allowance:
                    return s
                if qty < allowance and (best is None or qty > best[0]):
                    best = (qty, s)
                if qty < allowance and end == maximum:
                    break
                size = min(maximum - start, size + allowance - qty)
            if best and not exact:
                return best[1]
        return best[1] if best and not exact else None

    def section_and_chapter(self, point):
        i = bisect.bisect_right(self.points, point) - 1
        if i < 0:
            return None, None
        h = self.heads[i]
        end = len(self.body.text)
        tail = self.points[i + 1] if i + 1 < len(self.points) else end
        section = (self.clean(h.at, tail), h.title)
        # A branch must genuinely include distinct child sections around the hit.
        for j in range(i, -1, -1):
            branch = self.heads[j]
            if j < i and branch.depth >= h.depth:
                continue
            k = next((k for k in range(j + 1, len(self.heads)) if self.heads[k].depth <= branch.depth), len(self.heads))
            if k <= i or k <= j + 1:
                continue
            upper = self.points[k] if k < len(self.points) else end
            if branch.at == h.at and upper == tail:
                continue
            return section, (self.clean(branch.at, upper), branch.title)
        return section, None

    def anchor(self, span, words):
        offsets = self.body.at
        start = bisect.bisect_left(offsets, span.lo)
        end = bisect.bisect_left(offsets, span.hi)
        candidates = []
        for j in range(start, max(start + 1, end - 26), 45):
            lo, hi = offsets[j], offsets[min(j + 90, end)]
            if not self.body.text[lo:hi].strip():
                continue
            candidates.append((len(words & set(terms(self.body.text[lo:hi]))), -j, j))
        best = max(candidates)[2] if candidates else start
        s = self.clean(offsets[best], offsets[min(end, best + 96)])
        if s is None:
            s = self.clean(span.lo, span.hi)
        return s, s.lo

    def offers(self, question, vector):
        ranked = np.argsort(-self.index.scores(question, vector), kind="stable")
        hits = []
        for n in ranked:
            span = self.base[n]
            if not self.body.text[span.lo : span.hi].strip() or any(
                min(h.hi, span.hi) - max(h.lo, span.lo) > 0 for h in hits
            ):
                continue
            hits.append(span)
            if len(hits) == 3:
                break
        result = {a: {"options": {}, "menu": []} for a in ARMS}
        views = []
        for j, span in enumerate(hits, 1):
            lead, point = self.anchor(span, set(terms(question)))
            opening = self.view(lead)
            views.append(opening)
            section, chapter = self.section_and_chapter(point)
            near = self.clean(span.lo, span.hi)
            for code, default, unit in (("N", 500, None), ("M", 1500, section), ("L", MAX_READ, chapter)):
                fallback = near if code == "N" else self.window(point, default)
                if fallback is None:
                    fallback = near
                actual, control, kind, label = fallback, fallback, "window", ""
                if code == "N":
                    kind = "nearby"
                elif unit and unit[0]:
                    parent, heading = unit
                    cost = tokens(self.body.card(parent))
                    if 72 <= cost <= MAX_READ and parent.lo <= point < parent.hi:
                        match = self.window(point, cost, exact=True)
                        # Identical spans keep pricing exact when a distinct neutral cut cannot be made.
                        actual, control = parent, match or parent
                        kind = "section" if code == "M" else "chapter"
                        label = short(heading, 20)
                key = f"H{j}{code}"
                vs = {a: self.view(s) for a, s in zip(ARMS, (control, actual), strict=True)}
                assert vs["windows"]["tokens"] == vs["headings"]["tokens"]
                for a in ARMS:
                    v = vs[a]
                    metadata = {
                        "kind": kind if a == "headings" else ("nearby" if code == "N" else "window"),
                        "sourceKind": kind,
                        "sameSpan": control == actual,
                        "cost": v["tokens"],
                        "hit": j,
                    }
                    if a == "headings" and label:
                        caption = f"whole {kind} · {label}"
                    elif code == "N":
                        caption = "nearby passage"
                    else:
                        preview = short(" ".join(v["sources"][0]["text"].split()), 20)
                        caption = f"contiguous window · {preview}"
                    result[a]["options"][key] = {**metadata, "view": v}
                    result[a]["menu"].append(f"{key} | {v['tokens']} tokens | {caption}")
        text = "\n\n".join(v["text"] for v in views)
        opening = {"text": text, "tokens": tokens(text), "sources": [z for v in views for z in v["sources"]]}
        for a in ARMS:
            result[a]["opening"] = opening
            result[a]["menu"] = "\n".join(result[a]["menu"])
        return result
