"""Infer reading units in hard-wrapped plain text while preserving original source locations."""

import re
import time
from collections import Counter, defaultdict

import numpy as np

from demo.library_transfer.allocator.engine import compact_locations
from demo.library_transfer.reader.engine import Hybrid, tokens

NUMBER = re.compile(
    r"^(?:(?:chapter|section|article|part|appendix|book)\s+(?:[A-Z0-9IVXLCDM]+)\b|(?:\d+(?:\.\d+){1,4}|[IVXLCDM]+\.)\s+[A-Z])",
    re.I,
)
PAGE = re.compile(r"^(?:(?:page|p\.)\s*)?\d{1,4}(?:\s*(?:of|/|–|-)\s*\d{1,4})?$", re.I)
SENTENCE = re.compile(r"""[.!?:;]["'”’\])]*$""")


def title(line, isolated):
    t = line.strip()
    if not t:
        return False
    if t.startswith("#") and re.match(r"^#{1,6}\s", t):
        return True
    if not 2 <= len(t) <= 105 or len(t.split()) > 14:
        return False
    if NUMBER.match(t):
        return True
    letters = [c for c in t if c.isalpha()]
    if (
        len(letters) > 4
        and len(t.split()) > 1
        and sum(c.isupper() for c in letters) > 0.93 * len(letters)
        and not re.search(r"[=|<>]", t)
    ):
        return True
    return isolated and 2 <= len(t.split()) <= 8 and t.istitle() and not SENTENCE.search(t)


class LayoutIndex:
    def __init__(self, e):
        self.e = e
        self.keys = []
        self.heading = []
        self.unit_text = []
        self.doc = []
        total_heads = 0
        running = 0
        for doc, items in e.by_doc.items():
            lines = e.lines[doc]
            freq = Counter(s.strip().casefold() for s in lines if s.strip())
            current = []
            section = None
            size = 0

            def flush(heading, source_doc):
                nonlocal current, size
                if current:
                    self.keys.append(list(current))
                    self.heading.append(heading)
                    self.doc.append(source_doc)
                    joined = " ".join(e.atoms[k].text.strip() for k in current)
                    self.unit_text.append(re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", joined))
                    current = []
                    size = 0

            prior_line = 0
            prev = ""
            for k in items:
                a = e.atoms[k]
                line = a.line
                txt = a.text
                full = lines[line - 1].strip()
                if PAGE.fullmatch(full) or (len(full) < 65 and freq[full.casefold()] >= 6):
                    running += 1
                    continue
                before_blank = line == 1 or not lines[line - 2].strip()
                after_blank = line == len(lines) or not lines[line].strip()
                if a.a == len(lines[line - 1]) - len(lines[line - 1].lstrip()) and title(
                    full, before_blank and after_blank
                ):
                    flush(section, doc)
                    section = k
                    total_heads += 1
                    prior_line = line
                    prev = txt
                    continue
                weight = tokens(txt) + 1
                table = full.startswith("|") and full.endswith("|")
                if current and (
                    line > prior_line + 1 or size + weight > 175 or (size >= 55 and SENTENCE.search(prev)) or table
                ):
                    flush(section, doc)
                current.append(k)
                size += weight
                prior_line = line
                prev = txt
                if table:
                    flush(section, doc)
            flush(section, doc)
        self.stats = {
            "units": len(self.keys),
            "detectedHeadings": total_heads,
            "pageOrRunningFragmentsSkippedInIndex": running,
        }
        labels = [e.titles[d] for d in self.doc]
        self.raw = (
            Hybrid([label + "\n" + s for label, s in zip(labels, self.unit_text, strict=True)], e.encoder)
            if self.keys
            else None
        )
        self.context = (
            Hybrid(
                [
                    label + "\n" + (e.atoms[h].text if h is not None else "") + "\n" + s
                    for label, h, s in zip(labels, self.heading, self.unit_text, strict=True)
                ],
                e.encoder,
            )
            if self.keys
            else None
        )
        underlying = defaultdict(set)
        for i, p in enumerate(e.flat):
            for k in p.keys:
                underlying[k].add(i)
        self.owners = [sorted({i for k in keys for i in underlying[k]}) for keys in self.keys]

    def packet(self, q, mode, cap=900):
        start = time.perf_counter()
        e = self.e
        v = e.encoder.encode([q], cache=False)[0]
        embedded = time.perf_counter()
        raw, order = e._direct(q, v)
        if self.raw is None:
            return e.packet(q, "flat", cap)
        plain = self.raw.scores(q, v)
        score = (
            plain
            if mode == "reflow"
            else 0.44 * plain
            + 0.31 * self.context.scores(q, v)
            + 0.25 * np.array([max(raw[j] for j in pp) for pp in self.owners])
        )
        rank = np.argsort(-score, kind="stable")
        groups = []
        for i in rank:
            keys = self.keys[i]
            h = self.heading[i]
            dep = sorted({e.dependencies[k] for k in keys if k in e.dependencies})
            groups.append(([h] if mode != "reflow" and h is not None and len(groups) < 5 else []) + dep + keys)
        if mode == "protected":
            groups = [list(e.flat[order[0]].keys)] + groups
        view = e._pack(groups, cap)
        if mode != "reflow":
            view = compact_locations(view, e.lines)
        return {
            **view,
            "retrievalMs": (time.perf_counter() - start) * 1000,
            "queryEmbeddingMs": (embedded - start) * 1000,
        }

    def close(self):
        if self.raw:
            self.raw.db.close()
            self.context.db.close()
