"""Hybrid flat, neighborhood and hierarchy-aware retrieval with the same source budget."""

from __future__ import annotations

import hashlib
import itertools
import re
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import tiktoken

from .dense import MODEL

TOK = tiktoken.get_encoding("cl100k_base")
BUDGET = 900
STOP = frozenset(
    (
        "a an and are as at be by can did do does for from how i if in into is it its may of on or should that "
        "the their this to under was were what when where which who why will with would"
    ).split()
)
WORD = re.compile(r"[^\W_]+", re.UNICODE)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+)")
LIST = re.compile(r"^\s*(?:[-*+]|(?:\d+|[a-zA-Z])[.)]|\([a-zA-Z0-9]+\))\s+")
DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")


@lru_cache(maxsize=32768)
def tokens(text):
    return len(TOK.encode_ordinary(text))


def clean(text):
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text).strip("#*_ ")


def terms(text):
    return list(dict.fromkeys(w for w in WORD.findall(text.casefold()) if w not in STOP))


def slices(line):
    """Original Unicode offsets. Oversized physical paragraphs retain all their source characters."""
    start = len(line) - len(line.lstrip())
    while start < len(line):
        if tokens(line[start:]) <= 112:
            yield start, len(line)
            return
        width = min(760, len(line) - start)
        left, right = start + 1, start + width
        while left < right:
            mid = (left + right + 1) // 2
            if tokens(line[start:mid]) <= 105:
                left = mid
            else:
                right = mid - 1
        candidates = list(re.finditer(r"(?<=[.!?])\s+|\s+", line[start:left]))
        after = [m.start() for m in candidates if m.start() > (left - start) * 0.5]
        end = start + after[-1] if after else left
        yield start, end
        start = end
        while start < len(line) and line[start].isspace():
            start += 1


@dataclass(frozen=True)
class Atom:
    doc: str
    line: int
    a: int
    b: int
    text: str
    path: tuple[str, ...]
    section: int
    head: bool
    group: int


@dataclass(frozen=True)
class Unit:
    doc: str
    start: int
    end: int
    path: tuple[str, ...]
    text: str
    keys: tuple[int, ...]
    section: int


LEXICAL_WEIGHT = 0.70


class Hybrid:
    def __init__(self, texts, encoder):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE item USING fts5(body, tokenize='porter unicode61')")
        self.db.executemany("INSERT INTO item(rowid,body) VALUES (?,?)", enumerate(texts, 1))
        self.vectors = encoder.encode(texts)

    def scores(self, q, vector):
        n = len(self.vectors)
        cosine = self.vectors @ vector
        dr = np.argsort(-cosine, kind="stable")
        score = np.zeros(n)
        score[dr] = (1 - LEXICAL_WEIGHT) / (12 + np.arange(n))
        words = terms(q)[:64]
        if words:
            expr = " OR ".join('"' + w + '"' for w in words)
            matches = self.db.execute("SELECT rowid FROM item WHERE item MATCH ? ORDER BY bm25(item),rowid", (expr,))
            for i, (idx,) in enumerate(matches):
                score[idx - 1] += LEXICAL_WEIGHT / (12 + i)
        return score


def windows(ids, atoms, limit, overlap):
    i = 0
    while i < len(ids):
        j = i
        used = 0
        while j < len(ids):
            size = tokens(atoms[ids[j]].text) + 1
            if j > i and used + size > limit:
                break
            used += size
            j += 1
        yield ids[i:j]
        if j == len(ids):
            break
        k, retained = j, 0
        while k > i + 1 and retained + tokens(atoms[ids[k - 1]].text) + 1 <= overlap:
            k -= 1
            retained += tokens(atoms[ids[k]].text) + 1
        i = k


class Engine:
    def __init__(self, corpus, encoder, extra_records=()):
        start = time.perf_counter()
        self.encoder = encoder
        self.corpus = Path(corpus)
        self.atoms = []
        self.lines = {}
        self.digests = {}
        self.sections = {}
        self.by_doc = {}
        self.titles = {}
        self.flat = []
        self.units = []
        self.dependencies = {}
        for file in sorted(self.corpus.rglob("*")):
            if file.is_file() and file.suffix.lower() in {".txt", ".md", ".markdown"}:
                self._ingest(file)
        if not self.atoms:
            raise ValueError("No source text in corpus")
        self.flat_index = Hybrid([self.label(u.doc) + "\n" + u.text for u in self.flat], encoder)
        baseline_done = time.perf_counter()
        self.unit_index = Hybrid([self._unit_text(u) for u in self.units], encoder)
        self.sec_list = list(self.sections)
        self.docs = list(self.by_doc)
        self.sec_index = Hybrid([self._summary(self.sections[s]) for s in self.sec_list], encoder)
        self.doc_index = Hybrid(
            [
                self.label(d)
                + "\n"
                + " | ".join(dict.fromkeys(" / ".join(self.atoms[k].path) for k in self.by_doc[d]))[:3000]
                for d in self.docs
            ],
            encoder,
        )
        self.sec_pos = {k: i for i, k in enumerate(self.sec_list)}
        self.doc_pos = {k: i for i, k in enumerate(self.docs)}
        flat_for_atom = defaultdict(list)
        for i, p in enumerate(self.flat):
            for k in p.keys:
                flat_for_atom[k].append(i)
        self.flat_parents = [sorted({i for k in u.keys for i in flat_for_atom[k]}) for u in self.units]
        structure_done = time.perf_counter()
        self.extra_records = list(extra_records)
        self.alias_index = None
        self.alias_targets = []
        if self.extra_records:
            self.alias_index = Hybrid(
                [self.label(r["document"]) + "\n" + r["text"] for r in self.extra_records], encoder
            )
            for r in self.extra_records:
                d, lo, hi = r["document"], r["start_line"], r["end_line"]
                if d not in self.lines or not 1 <= lo <= hi <= len(self.lines[d]):
                    raise ValueError(f"Unknown source range {d}:{lo}-{hi}")
                self.alias_targets.append(
                    [i for i, u in enumerate(self.units) if u.doc == d and u.start <= hi and lo <= u.end]
                )
        end = time.perf_counter()
        self.stats = dict(
            model=MODEL,
            documents=len(self.docs),
            flatPassages=len(self.flat),
            structuralUnits=len(self.units),
            sections=len(self.sec_list),
            aliases=len(self.extra_records),
            flatBuildMs=(baseline_done - start) * 1000,
            additionalStructureMs=(structure_done - baseline_done) * 1000,
            additionalAliasesMs=(end - structure_done) * 1000,
            sourceSHA256=self.digests,
        )

    def label(self, d):
        return d + " | " + self.titles[d]

    def _unit(self, keys):
        a, b = self.atoms[keys[0]], self.atoms[keys[-1]]
        return Unit(a.doc, a.line, b.line, a.path, "\n".join(self.atoms[k].text for k in keys), tuple(keys), a.section)

    def _ingest(self, file):
        doc = file.relative_to(self.corpus).as_posix()
        raw = file.read_bytes()
        lines = raw.decode("utf-8-sig").splitlines()
        self.digests[doc] = hashlib.sha256(raw).hexdigest()
        self.lines[doc] = lines
        title = next((clean(m[2]) for line in lines if (m := HEADING.match(line)) and len(m[1]) == 1), Path(doc).stem)
        self.titles[doc] = title
        headings = {}
        section = 0
        group = 0
        keys = []
        sections = defaultdict(list)
        header = None
        for n, line in enumerate(lines, 1):
            if not line.strip():
                group += 1
                header = None
                continue
            heading = HEADING.match(line)
            if heading:
                depth = len(heading[1])
                headings = {k: v for k, v in headings.items() if k < depth}
                headings[depth] = clean(heading[2])
                section += 1
                group += 1
            path = tuple(headings.values()) or (title,)
            is_table = line.count("|") >= 2
            divider = bool(DIVIDER.match(line))
            for a, b in slices(line):
                k = len(self.atoms)
                self.atoms.append(Atom(doc, n, a, b, line[a:b], path, section, bool(heading), group))
                sections[section].append(k)
                keys.append(k)
                if is_table and header is not None and not divider:
                    self.dependencies[k] = header
            if is_table and n < len(lines) and DIVIDER.match(lines[n]):
                header = keys[-1]
            if not is_table:
                header = None
        if not keys:
            return
        self.by_doc[doc] = keys
        for ids in windows(keys, self.atoms, 190, 40):
            self.flat.append(self._unit(ids))
        for sec, ids in sections.items():
            self.sections[(doc, sec)] = ids
            body = [k for k in ids if not self.atoms[k].head and not DIVIDER.match(self.atoms[k].text)]
            if not body:
                body = ids
            # Preserve authored paragraphs while retaining short enumerations as one source unit.
            current = []
            for _, groupids in itertools.groupby(body, key=lambda k: self.atoms[k].group):
                parts = list(groupids)
                itemized = any(self.atoms[k].text.count("|") >= 2 for k in parts)
                if itemized:
                    if current:
                        self.units.append(self._unit(current))
                        current = []
                    for k in parts:
                        self.units.append(self._unit([k]))
                    continue
                for block in windows(parts, self.atoms, 125, 0):
                    if current and sum(tokens(self.atoms[k].text) + 1 for k in current + block) > 78:
                        self.units.append(self._unit(current))
                        current = []
                    current.extend(block)
            if current:
                self.units.append(self._unit(current))

    def _unit_text(self, u):
        contexts = sorted({self.dependencies[k] for k in u.keys if k in self.dependencies})
        context = "\n".join(self.atoms[k].text for k in contexts)
        return "\n".join(filter(None, [self.label(u.doc), " / ".join(u.path), context, u.text]))

    def _summary(self, ids):
        first = self.atoms[ids[0]]
        chosen = [self.atoms[k].text for k in ids if not self.atoms[k].head and not DIVIDER.match(self.atoms[k].text)]
        vocab = Counter(w for s in chosen for w in terms(s) if len(w) > 3)
        return "\n".join(
            [
                self.label(first.doc),
                " / ".join(first.path),
                " ".join(chosen[:3])[:430],
                " ".join(w for w, _ in vocab.most_common(14)),
            ]
        )

    def _direct(self, query, vector):
        score = self.flat_index.scores(query, vector)
        return score, list(np.argsort(-score, kind="stable"))

    def _structured(self, query, vector, raw, aliases=False):
        uq = self.unit_index.scores(query, vector)
        sec = self.sec_index.scores(query, vector)
        doc = self.doc_index.scores(query, vector)
        score = np.array(
            [
                0.60 * uq[i]
                + 0.23 * max(raw[j] for j in self.flat_parents[i])
                + 0.13 * sec[self.sec_pos[(u.doc, u.section)]]
                + 0.04 * doc[self.doc_pos[u.doc]]
                for i, u in enumerate(self.units)
            ]
        )
        if aliases and self.alias_index:
            a = self.alias_index.scores(query, vector)
            contrib = np.zeros(len(score))
            for ai, members in enumerate(self.alias_targets):
                for i in members:
                    contrib[i] = max(contrib[i], a[ai])
            score = 0.62 * score + 0.38 * contrib
        return list(np.argsort(-score, kind="stable"))

    def _source(self, k):
        a = self.atoms[k]
        return dict(
            document=a.doc,
            start_line=a.line,
            end_line=a.line,
            start_char=a.a,
            end_char=a.b,
            text=a.text,
            citation=f"{a.doc}:L{a.line}-L{a.line}",
            source_sha256=self.digests[a.doc],
        )

    def packet(self, question, arm="structure", budget=BUDGET, document=None):
        if arm not in {"flat", "nearby", "structure", "aliases"} or not question.strip() or not 48 <= budget <= 6000:
            raise ValueError("Invalid retrieval arm, query or evidence budget")
        if document is not None and document not in self.by_doc:
            raise ValueError("Unknown source document")
        start = time.perf_counter()
        vector = self.encoder.encode([question], cache=False)[0]
        embedded = time.perf_counter()
        raw, rank = self._direct(question, vector)
        if arm in {"flat", "nearby"}:
            groups = []
            for j in rank:
                p = self.flat[j]
                if document is not None and p.doc != document:
                    continue
                slots = list(p.keys)
                if arm == "nearby":
                    siblings = self.by_doc[p.doc]
                    first, last = p.keys[0], p.keys[-1]
                    # Offer two adjacent original units on either side of the ranked passage.
                    slots = list(range(max(siblings[0], first - 2), min(siblings[-1], last + 2) + 1))
                groups.append(slots)
        else:
            rank = self._structured(question, vector, raw, aliases=arm == "aliases")
            groups = []
            for i in rank:
                u = self.units[i]
                if document is not None and u.doc != document:
                    continue
                header = sorted({self.dependencies[k] for k in u.keys if k in self.dependencies})
                first = self.sections[u.doc, u.section][0]
                label = [first] if len(groups) < 2 and self.atoms[first].head else []
                groups.append(label + header + list(u.keys))
        packed = self._pack(groups, budget)
        end = time.perf_counter()
        return {**packed, "retrievalMs": (end - start) * 1000, "queryEmbeddingMs": (embedded - start) * 1000}

    def _pack(self, groups, budget):
        selected = set()
        cards = []
        rows = []
        costs = 0
        for ids in groups:
            new = list(dict.fromkeys(k for k in ids if k not in selected))
            if not new:
                continue
            # One location per physically contiguous source run. Repeated characters are never double-counted.
            for _, run in itertools.groupby(enumerate(new), key=lambda t: t[1] - t[0]):
                keys = [k for _, k in run]
                while keys:
                    first, last = self.atoms[keys[0]], self.atoms[keys[-1]]
                    body = "\n".join(self.atoms[k].text for k in keys)
                    card = f"[{first.doc}:L{first.line}-L{last.line}]\n{body}"
                    if (
                        costs + tokens(card) + (2 if cards else 0) <= budget
                        and tokens("\n\n".join(cards + [card])) <= budget
                    ):
                        cards.append(card)
                        rows.extend(self._source(k) for k in keys)
                        selected.update(keys)
                        costs = tokens("\n\n".join(cards))
                        break
                    keys.pop()
            if budget - costs < 28:
                break
        text = "\n\n".join(cards)
        return {"text": text, "sources": rows, "tokens": tokens(text)}

    def outline(self, document):
        """Expose original headings, bounded read costs and revision for an agent's next source read."""
        if document not in self.by_doc:
            raise ValueError("Unknown source document")
        return [
            {
                "document": document,
                "section": section,
                "revision": self.digests[document],
                "path": list(self.atoms[keys[0]].path),
                "start_line": self.atoms[keys[0]].line,
                "end_line": self.atoms[keys[-1]].line,
                "sourceTokens": tokens("\n".join(self.atoms[k].text for k in keys)),
            }
            for (doc, section), keys in self.sections.items()
            if doc == document
        ]

    def open_section(self, document, section, revision, budget=BUDGET, start_line=None):
        if revision != self.digests.get(document) or (document, section) not in self.sections:
            raise ValueError("Unknown section or stale revision")
        if not 48 <= budget <= 6000:
            raise ValueError("Invalid reading budget")
        keys = self.sections[document, section]
        start = self.atoms[keys[0]].line if start_line is None else start_line
        if not self.atoms[keys[0]].line <= start <= self.atoms[keys[-1]].line:
            raise ValueError("Source line outside section")
        read_keys = []
        content_tokens = 0
        for key in keys:
            atom = self.atoms[key]
            if atom.line < start:
                continue
            read_keys.append(key)
            content_tokens += tokens(atom.text)
            if content_tokens >= budget + 128:
                break
        return self._pack([read_keys], budget)

    def close(self):
        for x in (self.flat_index, self.unit_index, self.sec_index, self.doc_index, self.alias_index):
            if x:
                x.db.close()
