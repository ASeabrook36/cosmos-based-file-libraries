"""Local paired reader for definitions and scoped exceptions in Markdown source passages."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import tiktoken

from .section_discovery import QUERY_CHARS, STOP, Section, load_sections
from .section_mcp import QUERY, Server, serve

ENC = tiktoken.get_encoding("cl100k_base")
EXTRA_TOKENS = 190
BASE_HITS = 2
EXTRA_LINES = 24
TERM_WORD = r"[\w’'-]+"
TERM = rf"{TERM_WORD}(?:\s+{TERM_WORD}){{0,6}}"
LIST = re.compile(r"^\s*(?:[-*+]\s+|[a-zA-Z0-9]+[.)]\s+|\([a-zA-Z0-9]+\)\s+|\d+(?:\.\d+)+\.?\s+)")
PREFIX = re.compile(r"^\s*(?:(?:[-*+]\s+|\(?[a-z0-9]+[.)]\s+|\d+(?:\.\d+)+\.?\s+)\s*)*", re.I)
LEXICON = re.compile(r"\b(?:definitions?|defined terms|terminology|glossary|interpretation)\b", re.I)
EXCEPTION = re.compile(
    r"\b(?:exceptions?|exemptions?|exempt|except|unless|notwithstanding|(?:does|do|shall|will) not apply)\b", re.I
)
EX_HEADING = re.compile(r"\b(?:exceptions?|exemptions?|exclusions?|special cases?|carve.outs?)\b", re.I)
CLAUSE = r"(\d+(?:\.\d+)*(?:\([a-z\d]+\))*)"
CLAUSE_HEAD = re.compile(r"^\s*(?:(?:sections?|articles?|paragraphs?|rules?)\s+|§\s*)?" + CLAUSE + r"(?!\w)", re.I)
CLAUSE_REF = re.compile(r"(?:\b(?:sections?|articles?|paragraphs?|rules?)\s+|§\s*)" + CLAUSE, re.I)
SCOPE = re.compile(r"(?:\bfor (?:the )?purposes? of|\bas used in|\bonly (?:in|for))\s+(?:this )?", re.I)
EXPLICIT_SCOPE = re.compile(r"(?:section|article|paragraph|clause|rule)\b", re.I)
LINK = re.compile(r"\[([^\]]+)\]\(([^() #]*)#([^() ]+)\)")
OP = r"(?:shall mean|means?|is defined as|refers? to|is understood to mean|has the meaning|includes?)\b"
MARK = r'(?:["“«‘]|\*\*|`|__)'
ENDMARK = r'(?:["”»’]|\*\*|`|__)'
QUOTED_DEF = re.compile(MARK + r"(" + TERM + r")" + ENDMARK + r"\s*[,;:]?\s*" + OP, re.I)
PLAIN_DEF = re.compile(r"^(?:the term\s+)?(" + TERM + r")\s+" + OP, re.I)
LABEL = re.compile(r"^" + MARK + r"(" + TERM + r")" + ENDMARK + r"\s*(?:[:–—-]|\s+is\b)", re.I)
GLOSSARY_LABEL = re.compile(r"^(" + TERM + r")\s*(?:\s+[–—-]\s+|:\s+)", re.I)
GENERIC_TERMS = set("a an any it this that policy agreement section terms definition definitions term such".split())
TOPIC_STOP = STOP | set(
    "must may shall should under only within does apply applies section sections rule rules terms use used "
    "unless except exception exceptions exemption document users using general following such above below "
    "other also these this their they will have has the with any may include must should first more".split()
)


def count(text):
    return len(ENC.encode(text, disallowed_special=()))


def words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def slug(text):
    return re.sub(r"[^\w -]", "", text.casefold()).strip().replace(" ", "-")


@dataclass(frozen=True)
class Passage:
    section: Section
    start: int
    end: int

    @property
    def text(self):
        return self.section.document.read(self.start, self.end).rstrip("\r\n")

    @property
    def name(self):
        return self.section.document.name

    @property
    def path(self):
        return self.section.path

    @property
    def ref(self):
        return f"{self.name}:L{self.start}-L{self.end}"

    def keys(self):
        return [(self.name, i) for i in range(self.start, self.end + 1)]


def paragraphs(section):
    """Retain exact lines. Keep short, wrapped paragraphs and their list continuations together."""
    start = None
    size = 0
    for n in range(section.start, section.end + 1):
        raw = section.document.lines[n - 1]
        heading = re.match(r"^ {0,3}#{1,6}\s+", raw)
        if not raw.strip() or heading or LIST.match(raw) or size + len(raw) > 750:
            if start is not None:
                yield Passage(section, start, n - 1)
            start = None
            size = 0
        if raw.strip() and not heading:
            start = n if start is None else start
            size += len(raw)
    if start is not None:
        yield Passage(section, start, section.end)


def defined_terms(p):
    text = " ".join(p.text.split())
    body = PREFIX.sub("", text, count=1)
    lexicon = any(LEXICON.search(h) for h in p.path[1:])
    names = [m[1] for m in QUOTED_DEF.finditer(text)]
    # A definition operator alone does not turn an arbitrary sentence into a definition.
    for pattern in (PLAIN_DEF, LABEL, GLOSSARY_LABEL):
        match = pattern.match(body)
        if not match:
            continue
        candidate = match[1]
        if lexicon or pattern is LABEL or (pattern is PLAIN_DEF and candidate[0].isupper()):
            names.append(candidate)
    if lexicon and len(p.path) > 2 and LEXICON.search(p.path[-2]) and not LEXICON.search(p.path[-1]):
        if p.start <= p.section.start + 2 and len(words(p.path[-1])) <= 6:
            names.append(p.path[-1])
    return {s.casefold() for s in names if s.casefold() not in GENERIC_TERMS and len(s) > 1}


def definition_scope(p):
    """An explicitly local definition cannot silently escape its section."""
    for i, title in enumerate(p.path[1:], 1):
        if LEXICON.search(title):
            scope = p.path[:i]
            break
    else:
        # Inline definitions belong to their authored section. A document introduction can govern all its children.
        scope = p.path
    where = SCOPE.search(p.text)
    if where and re.match(r"(?:agreement|license|instrument|document|policy|manual)\b", p.text[where.end() :], re.I):
        return p.path[:1], None
    if where and EXPLICIT_SCOPE.match(p.text, where.end()):
        match = CLAUSE_REF.match(p.text, where.end())
        if match:
            return scope, match[1].casefold()
        return p.path, None
    return scope, None


def clause_numbers(p):
    return {m[1].casefold() for h in p.path[1:] if (m := CLAUSE_HEAD.match(h))}


def reverse_exception(text, numbers):
    for ref in CLAUSE_REF.finditer(text):
        if ref[1].casefold() not in numbers:
            continue
        before = text[max(0, ref.start() - 75) : ref.start()]
        after = text[ref.end() : ref.end() + 90]
        if re.search(
            r"(?:notwithstanding|exception to|exempt from|excluded from)\s+(?:the provisions? of\s+)?$", before, re.I
        ):
            return True
        if re.match(r"\s+(?:(?:does|do|shall|will) not apply|excludes?)\b", after, re.I):
            return True
    return False


def topics(text):
    return {w for w in words(text) if w not in TOPIC_STOP and len(w) > 2}


def display(row):
    suffix = " …" if row["partial"] else ""
    return row["citation"] + " | " + row["text"] + suffix


def packet(rows):
    text = "\n".join(map(display, rows))
    return {"text": text, "sources": rows, "tokens": count(text)}


class GoverningLibrary:
    def __init__(self, corpus):
        self.arm = "passages"
        self.sections = load_sections(Path(corpus))
        self.docs = {s.document.name: s.document for s in self.sections}
        self.path_counts = defaultdict(int)
        for section in self.sections:
            self.path_counts[section.path] += 1
        self.units = [p for s in self.sections for p in paragraphs(s)]
        self.defs = defaultdict(lambda: defaultdict(list))
        self.qualified = defaultdict(list)
        self.by_section = defaultdict(list)
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE hit USING fts5(path, body, tokenize='porter unicode61')")
        for index, p in enumerate(self.units, 1):
            self.by_section[p.section.reference].append(p)
            for term in defined_terms(p):
                self.defs[p.name][term].append(p)
            if EX_HEADING.search(p.path[-1]) or EXCEPTION.search(p.text):
                self.qualified[p.name].append(p)
            self.db.execute("INSERT INTO hit(rowid,path,body) VALUES(?,?,?)", (index, " / ".join(p.path), p.text))
        self.db.commit()

    def close(self):
        self.db.close()

    def hits(self, query):
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError(f"query must contain 1–{QUERY_CHARS} characters")
        tokens = list(dict.fromkeys(words(query)))
        terms = [t for t in tokens if t not in TOPIC_STOP] or tokens
        if not terms:
            return []
        expression = " OR ".join(f'"{term}"' for term in terms[:64])
        rows = self.db.execute(
            "SELECT rowid FROM hit WHERE hit MATCH ? ORDER BY bm25(hit,0.55,1.0),rowid LIMIT ?",
            (expression, BASE_HITS),
        )
        return [self.units[row[0] - 1] for row in rows]

    def candidates(self, seed):
        body = " ".join(seed.text.split())
        cited = {m[1].casefold() for m in CLAUSE_REF.finditer(body)}
        own_numbers = clause_numbers(seed)
        for term, definitions in self.defs[seed.name].items():
            if not re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", body, re.I):
                continue
            scopes = []
            for target in definitions:
                prefix, number = definition_scope(target)
                # Duplicate authored headings may label different revisions or scopes in a single file.
                if any(self.path_counts[prefix[:i]] > 1 for i in range(2, len(prefix) + 1)):
                    continue
                if seed.path[: len(prefix)] == prefix and (number is None or number in own_numbers):
                    scopes.append((len(prefix), target))
            if not scopes:
                continue
            depth = max(d for d, _ in scopes)
            choices = [p for d, p in scopes if d == depth]
            if len(choices) == 1 and choices[0] != seed:
                yield 70 + min(8, len(words(term))), choices[0], "definition", term
        # Linked headings resolve only to unique destinations in the published corpus.
        for label, filename, anchor in LINK.findall(body):
            doc = unquote(filename) if filename else seed.name
            if doc not in self.docs:
                continue
            sections = [s for s in self.sections if s.document.name == doc and slug(s.path[-1]) == unquote(anchor)]
            if len(sections) != 1:
                continue
            heading = sections[0].path[-1]
            if not (LEXICON.search(label) or EX_HEADING.search(label + " " + heading)):
                continue
            targets = self.by_section[sections[0].reference]
            if len(targets) == 1 and targets[0] != seed:
                yield 97, targets[0], "explicit-link", label
        source_terms = topics(body)
        for target in self.qualified[seed.name]:
            if target == seed:
                continue
            target_refs = {m[1].casefold() for m in CLAUSE_REF.finditer(target.text)}
            target_numbers = clause_numbers(target)
            dest_number = CLAUSE_HEAD.match(target.path[-1])
            if dest_number and dest_number[1].casefold() in cited & target_numbers and EXCEPTION.search(body):
                yield 91, target, "referenced-exception", dest_number[1]
                continue
            if target_refs & own_numbers and reverse_exception(target.text, own_numbers):
                yield 90, target, "exception-cites-rule", ", ".join(sorted(target_refs & own_numbers))
                continue
            shared = source_terms & topics(target.text)
            if not EX_HEADING.search(target.path[-1]):
                explicit = re.match(
                    r"(?:exception|exemption|except|unless|however|notwithstanding)\b",
                    PREFIX.sub("", target.text).lstrip("*_"),
                    re.I,
                )
                if seed.path == target.path and len(seed.path) >= 3 and explicit and len(shared) >= 2:
                    yield 74, target, "local-exception", " / ".join(seed.path[1:])
                continue
            scope = target.path[:-1]
            # A document-wide heading named "Exceptions" alone does not identify which rule it qualifies.
            if any(self.path_counts[scope[:i]] > 1 for i in range(2, len(scope) + 1)):
                continue
            if len(scope) < 2 or seed.path[: len(scope)] != scope or seed.path == target.path:
                continue
            unique_child = (
                len(scope) >= 3 and seed.path == scope and len(self.by_section[target.section.reference]) == 1
            )
            if len(shared) >= 2 or unique_child:
                yield 76 + min(8, len(shared)), target, "scoped-exception", " / ".join(scope[1:])

    def row(self, key):
        name, n = key
        raw = self.docs[name].lines[n - 1].rstrip("\r\n")
        return {
            "document": name,
            "source_sha256": self.docs[name].sha256,
            "start_line": n,
            "end_line": n,
            "citation": f"{name}:L{n}-L{n}",
            "text": raw,
            "start_char": 0,
            "end_char": len(raw),
            "partial": False,
        }

    def related(self, hits, query, covered):
        candidates = []
        query_terms = topics(query)
        for order, seed in enumerate(hits):
            for confidence, target, relation, trigger in self.candidates(seed):
                if any(k in covered for k in target.keys()):
                    continue
                relevance = len(query_terms & topics(target.text))
                candidates.append((confidence, min(3, relevance), -order, seed, target, relation, trigger))
        candidates.sort(key=lambda c: (-c[0], -c[1], -c[2], c[4].name, c[4].start))
        chosen, links, keys = [], [], set()
        for _, _, _, seed, target, relation, trigger in candidates:
            if any(k in keys for k in target.keys()):
                continue
            proposed = [self.row(k) for k in target.keys()]
            if count("\n".join(map(display, chosen + proposed))) > EXTRA_TOKENS:
                continue
            chosen.extend(proposed)
            keys.update(target.keys())
            links.append(
                {
                    "type": relation,
                    "trigger": trigger,
                    "seed": seed.ref,
                    "target": target.ref,
                    "targetPath": list(target.path),
                    "seedPath": list(seed.path),
                }
            )
            if len(links) == 2:
                break
        return chosen, links

    def nearby(self, hits, covered):
        rows = []
        seen = set(covered)
        for distance in range(1, 1 + max((len(self.docs[h.name].lines) for h in hits), default=0)):
            for h in hits:
                for n in (h.start - distance, h.end + distance):
                    key = h.name, n
                    if key in seen or not 1 <= n <= len(self.docs[h.name].lines):
                        continue
                    seen.add(key)
                    r = self.row(key)
                    if r["text"].strip():
                        rows.append(r)
                        if len(rows) >= EXTRA_LINES:
                            return rows
        return rows

    def pair(self, query, *, timings=None):
        times = {} if timings is None else timings
        start = time.perf_counter_ns()
        hits = self.hits(query)
        base = [self.row(k) for h in hits for k in h.keys()]
        times["searchMs"] = (time.perf_counter_ns() - start) / 1e6
        covered = {(r["document"], r["start_line"]) for r in base}
        start = time.perf_counter_ns()
        targets, links = self.related(hits, query, covered)
        times["resolveMs"] = (time.perf_counter_ns() - start) / 1e6
        start = time.perf_counter_ns()
        neighbors = self.nearby(hits, covered)
        prox = prefixes(neighbors)
        times["nearbyPackingMs"] = (time.perf_counter_ns() - start) / 1e6
        start = time.perf_counter_ns()
        target_ids = {r["citation"] for r in targets}
        linked = prefixes(targets + [r for r in neighbors if r["citation"] not in target_ids]) if targets else prox
        times["governingPackingMs"] = (time.perf_counter_ns() - start) / 1e6
        start = time.perf_counter_ns()

        # Both arms prefer complete source lines. A marked partial final line is allowed in both.
        # Consume a complete governing clause or use the identical proximity response on this question.
        def complete(rows):
            return target_ids <= {row["citation"] for row in rows if not row["partial"]}

        common = sorted(prox.keys() & linked.keys(), reverse=True)
        best = next((n for n in common if complete(linked[n])), None)
        if best is None:
            best = max(prox)
            linked, links = prox, []
        near, gov = packet(base + prox[best]), packet(base + linked[best])
        if near["tokens"] != gov["tokens"]:
            # Whole-packet equality accounts for BPE merges at the base/addition boundary.
            for n in common:
                if complete(linked[n]):
                    near, gov = packet(base + prox[n]), packet(base + linked[n])
                    if near["tokens"] == gov["tokens"]:
                        break
            else:
                near = gov = packet(base + prox[max(prox)])
                links = []
        times["matchMs"] = (time.perf_counter_ns() - start) / 1e6
        return {"base": base, "nearby": near, "governing": gov, "relations": links}


def prefixes(rows):
    """Whole words and exact original line prefixes, indexed by visible BPE cost including citations."""
    variants = {0: []}
    full = []
    text = ""
    for row in rows:
        raw = row["text"]
        prefix = text + row["citation"] + " | "
        if count(prefix) > EXTRA_TOKENS:
            break
        for m in re.finditer(r"\S+(?=\s|$)", raw):
            end = m.end()
            if end == len(raw):
                continue
            size = count(prefix + raw[:end] + " …")
            if size > EXTRA_TOKENS + 3:
                break
            if size <= EXTRA_TOKENS and size not in variants:
                variants[size] = [*full, {**row, "text": raw[:end], "end_char": end, "partial": True}]
        whole_text = prefix + raw
        size = count(whole_text)
        if size > EXTRA_TOKENS:
            break
        full.append(row)
        variants[size] = full.copy()
        text = whole_text + "\n"
    return variants


def build_pair(corpus, question):
    lib = GoverningLibrary(corpus)
    try:
        return lib.pair(question)
    finally:
        lib.close()


class PassageServer(Server):
    def __init__(self, library, arm):
        super().__init__(library)
        self.mode = arm
        self.tools = {
            "search_passages": (
                "Search local passages with additional original source lines. Cite the displayed file and line ranges.",
                {"query": QUERY},
                ["query"],
            )
        }

    def call(self, name, args):
        if name != "search_passages" or not isinstance(args, dict) or args.keys() != {"query"}:
            raise ValueError("Expected search_passages with a query")
        return {"text": self.library.pair(args["query"])[self.mode]["text"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--arm", choices=("nearby", "governing"), default="governing")
    parser.add_argument("--query", help="Print a single search. Without a query, serve MCP on stdio.")
    args = parser.parse_args()
    lib = GoverningLibrary(args.corpus)
    try:
        if args.query is None:
            serve(PassageServer(lib, args.arm))
        else:
            print(json.dumps(lib.pair(args.query)[args.arm], ensure_ascii=False, indent=2))
    finally:
        lib.close()


if __name__ == "__main__":
    main()
