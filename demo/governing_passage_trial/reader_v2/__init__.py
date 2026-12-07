"""Second frozen experiment: source-exact definitions, references and scoped qualifications."""

import html
import math
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from urllib.parse import unquote

from fli_demo import governing_passages as v1

QUAL = re.compile(
    r"\b(?:except(?:ion|ions)?|exempt(?:ion)?|unless|notwithstanding|provided (?:that|however)|"
    r"subject to|only (?:if|when|where|in)|(?:does|do|shall|will) not apply|however|"
    r"by default|alternatively|instead|cannot|may not|must not|shall not|"
    r"(?:is|are) not (?:required|permitted|allowed|considered)|otherwise|other than)\b",
    re.I,
)
RULE = re.compile(r"\b(?:must|may|shall|should|requires?|permitted|allowed|prohibited|entitled|cannot)\b", re.I)
LIMIT = re.compile(
    r"\b(?:for (?:the )?purposes? of|as used in|only for)\s+(?:(this|the)\s+)?"
    r"(section|article|paragraph|appendix|policy|license|agreement|document)\s*([\d.()]*)",
    re.I,
)
PROTECTED = re.compile(
    r"\b(?:archived?|obsolete|superseded|histor(?:y|ical)|examples?|sample|draft|appendix|annex)\b", re.I
)
NUM = re.compile(
    r"^\s*(?:(?:section|article|clause)\s+|§\s*)?(\d+(?:\.\d+)*(?:\([a-z0-9]+\))*)"
    r"(?:\.(?=\s)|\s|:|$)",
    re.I,
)
ANCHOR = re.compile(r"""(?:\b(?:name|id)=["']([^"']+)["']|\{#([^} ]+)\})""", re.I)
DEFS = re.compile(
    r"""["“‘]([\w][\w ’'-]{0,70})["”’]\s*(?:form\s+)?(?:shall\s+)?"""
    r"(?:means?|denotes?|refers? to|includes?|is defined as|has the meaning)\b",
    re.I,
)
PARENTERM = re.compile(r"""\(\s*(?:the\s+)?["“‘]([^"“”‘’()]{2,64})["”’]\s*\)""", re.I)
LEGEND = re.compile(
    r"^(?:[\-•]\s*)?(?:the term\s+)?([\w][\w ’'-]{0,60}?)\s*"
    r"(?:\s[–—-]\s|:\s|\b(?:means|refers to|is defined as)\b)",
    re.I,
)
MATCH = re.compile(r"\[([^\]]+)\]\(([^()\s]*)\)")
WORD = re.compile(r"[^\W_]+")
STOP = v1.TOPIC_STOP | set(
    "what why would could do did some much one if or by case also not applies according described "
    "part you your how new have because definition counts when without all about while than "
    "still another this its before both they company rule section same requirement version".split()
)
GENERIC = v1.GENERIC_TERMS | {"each", "the term", "and", "any person"}
COPULA = re.compile(
    r"^(?:(?:A|An|The)\s+)?([\w][\w ’'-]{1,45}?)\s+"
    r"(?:is (?:a|an|the process of) |occurs when |are (?:the |a type of ))",
    re.I,
)
ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|etc|no|sec|art|mr|dr)|\b\d+(?:\.\d+)*)\.$", re.I)


def cleaned(raw):
    return html.unescape(re.sub(r"<[^>]{1,180}>", "", raw)).translate(str.maketrans("", "", "*_`"))


def stem(word):
    word = word.casefold()
    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith(("us", "ss", "is")):
        return word[:-1]
    return word


def terms(raw):
    return {stem(w) for w in WORD.findall(cleaned(raw)) if len(w) > 2 and w.casefold() not in STOP}


def contains(text, phrase):
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?:s|es)?(?!\w)", text, re.I) is not None


def anchors(p):
    direct = NUM.match(cleaned(p.text))
    return v1.clause_numbers(p) | ({direct[1].casefold()} if direct else set())


def isolation(p):
    return tuple(h for h in p.path[1:] if PROTECTED.search(h))


def compatible(a, b):
    return a.name == b.name and isolation(a) == isolation(b)


def split_source(doc, line):
    """Sentence offsets within one immutable original line; suppress abbreviation and section-number boundaries."""
    raw = doc.lines[line - 1].rstrip("\r\n")
    start = len(raw) - len(raw.lstrip())
    for match in re.finditer(r"""[.!?](?:["”’)]*)\s+(?=[A-Z“"(\[*])""", raw):
        end = match.end()
        stripped = raw[start:end].rstrip()
        if len(stripped) < 20 or ABBREVIATION.search(stripped):
            continue
        yield start, start + len(stripped)
        start = end
    if raw[start:].strip():
        yield start, len(raw.rstrip())


@dataclass(frozen=True)
class Span:
    p: v1.Passage
    line: int
    start: int
    end: int
    raw: str
    content: frozenset


def row_for(reader, span):
    row = reader.row((span.p.name, span.line))
    return {
        **row,
        "text": span.raw,
        "start_char": span.start,
        "end_char": span.end,
        "partial": span.start != 0 or span.end != row["end_char"],
    }


def semantic_score(shared, weights):
    return sum(weights.get(t, 1.0) for t in shared)


def display(r):
    left = "… " if r["start_char"] else ""
    # The stored slice is exact. An ellipsis on a right- or two-sided excerpt is a display marker.
    right = " …" if r.get("right_clipped", r["partial"]) else ""
    return r["citation"] + " | " + left + r["text"] + right


def packet(rows):
    text = "\n".join(display(r) for r in rows)
    return {"text": text, "sources": rows, "tokens": v1.count(text)}


def packed_options(fixed, neighbors):
    # Keep every selected sentence intact. Either arm may take a marked whole-word prefix of its final nearby line.
    initial = "\n".join(display(r) for r in fixed)
    join = "\n" if initial else ""
    variants = {v1.count(initial): fixed}
    full = fixed.copy()
    prefix = initial + join
    for r in neighbors:
        head = prefix + r["citation"] + " | "
        if v1.count(head) > v1.EXTRA_TOKENS:
            break
        raw = r["text"]
        for m in re.finditer(r"\S+(?=\s|$)", raw):
            end = m.end()
            if end == len(raw):
                continue
            size = v1.count(head + raw[:end] + " …")
            if size > v1.EXTRA_TOKENS + 3:
                break
            if size <= v1.EXTRA_TOKENS and size not in variants:
                variants[size] = [*full, {**r, "end_char": end, "text": raw[:end], "partial": True}]
        size = v1.count(head + raw)
        if size > v1.EXTRA_TOKENS:
            break
        full.append(r)
        variants[size] = full.copy()
        prefix = head + raw + "\n"
    return variants


class GoverningLibrary(v1.GoverningLibrary):
    def __init__(self, corpus):
        super().__init__(corpus)
        self.sentences = defaultdict(list)
        self.definitions = defaultdict(lambda: defaultdict(list))
        self.section_spans = defaultdict(list)
        self.anchors = defaultdict(set)
        self.by_clause = defaultdict(list)
        docfreq = Counter()
        texts = {}
        code_lines = set()
        for name, doc in self.docs.items():
            fence = None
            for n, line in enumerate(doc.lines, 1):
                marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
                if fence or marker:
                    code_lines.add((name, n))
                if marker and fence is None:
                    fence = marker[1]
                elif marker and fence and marker[1].startswith(fence) and not marker[2].strip():
                    fence = None
        for p in self.units:
            for n in range(p.start, p.end + 1):
                if (p.name, n) in code_lines:
                    continue
                for lo, hi in split_source(p.section.document, n):
                    raw = p.section.document.lines[n - 1][lo:hi]
                    s = Span(p, n, lo, hi, raw, frozenset(terms(raw)))
                    self.sentences[p.name].append(s)
                    self.section_spans[p.section.reference].append(s)
                    for code in anchors(p):
                        self.by_clause[p.name, code].append(s)
                    docfreq.update(s.content)
                    text = cleaned(raw)
                    names = [m[1] for rx in (DEFS, PARENTERM) for m in rx.finditer(text)]
                    if any(v1.LEXICON.search(h) for h in p.path):
                        if m := LEGEND.match(v1.PREFIX.sub("", text)):
                            names.append(m[1])
                        if (
                            len(p.path) > 2
                            and v1.LEXICON.search(p.path[-2])
                            and not v1.LEXICON.search(p.path[-1])
                            and p.start <= p.section.start + 2
                        ):
                            names.append(p.path[-1])
                    elif m := LEGEND.match(v1.PREFIX.sub("", text)):
                        if re.search(r"\b(means|refers to|is defined as)\b", m[0], re.I) and len(m[1].split()) <= 4:
                            names.append(m[1])
                    subject = COPULA.match(v1.PREFIX.sub("", text))
                    if subject and len(subject[1].split()) <= 5:
                        subject_terms = terms(subject[1])
                        if subject_terms and subject_terms <= terms(" ".join(p.path[1:])):
                            names.append(subject[1])
                    for name in set(names):
                        name = " ".join(name.split()).casefold()
                        if 1 <= len(name.split()) <= 7 and name not in GENERIC:
                            self.definitions[p.name][name].append(s)
                    texts[(p.name, n)] = raw
        self.titles = defaultdict(set)
        for section in self.sections:
            if len(section.path) < 2:
                continue
            title = re.sub(r"\([^()]*\)", "", cleaned(section.path[1])).strip()
            tokens = v1.words(title)
            if 2 <= len(tokens) <= 16:
                self.titles[section.document.name].add(" ".join(tokens))
            # Numbered standards can be named without their subtitle or zero padding.
            lead = re.match(r"^([A-Za-z]{2,12})[- :]+0*(\d+)\b", title)
            if lead:
                self.titles[section.document.name].add(f"{lead[1].casefold()} {int(lead[2])}")
        self.weights = {w: math.log1p(len(texts) / c) for w, c in docfreq.items()}
        for section in self.sections:
            raw = section.document.read(section.start, section.end)
            ids = {v1.slug(cleaned(section.path[-1]))}
            for m in ANCHOR.finditer(raw[:500]):
                ids.add(m[1] or m[2])
            for key in ids:
                self.anchors[section.document.name, key.casefold()].add(section.reference)

    def permitted(self, seed, s):
        if not compatible(seed, s.p):
            return False
        context = cleaned(s.p.text)
        if m := LIMIT.search(context):
            if m[2].casefold() in {"section", "article", "paragraph", "appendix"}:
                code = m[3].rstrip(".").casefold()
                if code:
                    return code in anchors(seed)
                return bool(anchors(seed) & anchors(s.p)) or seed.section.reference == s.p.section.reference
        for i, title in enumerate(s.p.path):
            if v1.LEXICON.search(title):
                return seed.path[:i] == s.p.path[:i]
        return True

    def select(self, hits, query, covered):
        q = terms(query)
        matches = []
        query_title = " ".join(v1.words(query))
        named = {doc for doc, titles in self.titles.items() if any(contains(query_title, title) for title in titles)}
        for index, seed in enumerate(hits):
            if len(named) == 1 and seed.name not in named:
                continue
            body = cleaned(seed.text)
            st = terms(seed.text)
            qextra = q - st

            def add(span, rank, kind, why, authored, *, bias=0, qextra=qextra, index=index, seed=seed):
                if (span.p.name, span.line) in covered:
                    return
                overlap = semantic_score(q & span.content, self.weights)
                new = semantic_score(qextra & span.content, self.weights)
                score = rank + min(18, new * 1.1) + min(6, overlap * 0.20) + bias - index
                matches.append((score, span, seed, kind, why, authored))

            for label, href in MATCH.findall(seed.text):
                if "#" not in href:
                    continue
                name, anchor = href.split("#", 1)
                name = unquote(name) or seed.name
                if name.startswith("./"):
                    name = name[2:]
                choices = self.anchors.get((name, unquote(anchor).casefold()), ())
                if len(choices) != 1:
                    continue
                sections = self.section_spans[next(iter(choices))]
                for s in sections:
                    if name == seed.name and not compatible(seed, s.p):
                        continue
                    focus = terms(label + " " + s.p.path[-1])
                    if ((focus & q) or QUAL.search(s.raw) or v1.LEXICON.search(label)) and s.content & q:
                        add(s, 82, "authored-anchor", href, True)

            refs = {m[1].casefold() for m in v1.CLAUSE_REF.finditer(body)}
            for number in refs:
                targets = self.by_clause.get((seed.name, number), ())
                if len({s.p.path for s in targets if compatible(seed, s.p)}) > 1:
                    continue
                for s in targets:
                    if compatible(seed, s.p) and (s.content & q or QUAL.search(s.raw)):
                        add(s, 83, "authored-clause-reference", number, True)
            for term, defs in self.definitions[seed.name].items():
                valid = [s for s in defs if self.permitted(seed, s)]
                if not valid:
                    continue
                # A locally scoped definition overrides a general one only if the source states that scope.
                scoped = [
                    s
                    for s in valid
                    if LIMIT.search(cleaned(s.p.text))
                    or (any(v1.LEXICON.search(h) for h in s.p.path[2:]) and s.p.path[:-1] == seed.path[:-1])
                ]
                unique = scoped or valid
                if len({(s.line, s.start, s.end) for s in unique}) != 1:
                    continue
                definition = unique[0]
                if not contains(body, term):
                    continue
                words = term.split()
                importance = min(8, len(words) * 1.7 + semantic_score(terms(term) & q, self.weights))
                first = cleaned(seed.text).split(". ", 2)
                lead = seed.path[-1] + " " + " ".join(piece for piece in first[:2] if len(piece) < 75)
                if contains(lead, term):
                    importance += 13
                if (
                    len(words) == 1
                    and not (terms(term) & q or contains(lead, term))
                    and self.weights.get(stem(term), 0) < 3
                ):
                    continue
                if definition.p != seed:
                    add(definition, 59 if len(words) == 1 else 70, "authored-definition", term, True, bias=importance)
                else:
                    # A definition can be the discovery hit. Look for the rule that actually uses that term.
                    for s in self.sentences[seed.name]:
                        if not compatible(seed, s.p) or not contains(cleaned(s.raw), term):
                            continue
                        if not (QUAL.search(s.raw) or RULE.search(s.raw)):
                            continue
                        secondary = (q & s.content) - terms(term)
                        if not secondary:
                            continue
                        add(s, 72, "defined-term-used-in-rule", term, False, bias=importance)
            for s in self.sentences[seed.name]:
                if not compatible(seed, s.p) or not QUAL.search(cleaned(s.raw)):
                    continue
                shared = st & s.content
                same = seed.section.reference == s.p.section.reference
                if not (shared and q & s.content):
                    continue
                specificity = semantic_score(shared, self.weights)
                new = semantic_score(qextra & s.content, self.weights)
                if (same and len(shared) >= 2 and specificity >= 4 and (new >= 2 or len(q & s.content) >= 3)) or (
                    len(shared) >= 3 and specificity >= 9 and new >= 3 and len(q & s.content) >= 2
                ):
                    add(
                        s,
                        45 if same else 39,
                        "scoped-qualification-candidate",
                        ", ".join(sorted(shared, key=lambda w: (-self.weights.get(w, 0), w))[:5]),
                        False,
                        bias=min(7, specificity * 0.35),
                    )
        matches.sort(key=lambda m: (-m[0], m[1].p.name, m[1].line, m[1].start, m[3]))
        candidates = []
        seen = set()
        for score, s, seed, kind, trigger, authored in matches:
            k = (s.p.name, s.line)
            if k in seen:
                continue
            row = row_for(self, s)
            row["right_clipped"] = s.end < len(s.p.section.document.lines[s.line - 1].rstrip("\r\n"))
            if v1.count(display(row)) > v1.EXTRA_TOKENS:
                continue
            seen.add(k)
            candidates.append(
                (
                    row,
                    {
                        "type": kind,
                        "trigger": trigger,
                        "seed": seed.ref,
                        "target": row["citation"],
                        "targetStartChar": s.start,
                        "targetEndChar": s.end,
                        "seedPath": list(seed.path),
                        "targetPath": list(s.p.path),
                        "authored": authored,
                        "score": round(score, 3),
                    },
                )
            )
            if len(candidates) == 4:
                break
        return candidates

    def pair(self, query, *, timings=None):
        times = timings if timings is not None else {}
        now = time.perf_counter_ns
        t = now()
        hits = self.hits(query)
        base = [self.row(k) for h in hits for k in h.keys()]
        times["searchMs"] = (now() - t) / 1e6
        covered = {(r["document"], r["start_line"]) for r in base}
        t = now()
        candidates = self.select(hits, query, covered)
        times["resolveMs"] = (now() - t) / 1e6
        t = now()
        near = self.nearby(hits, covered)
        prox = packed_options([], near)
        times["nearbyPackingMs"] = (now() - t) / 1e6
        t = now()
        choices = []
        for row, meta in candidates:
            if v1.count("\n".join(display(r) for r, _ in choices + [(row, meta)])) <= v1.EXTRA_TOKENS:
                choices.append((row, meta))
            if len(choices) == 2:
                break
        t_pack = 0
        chosen = []
        near_result = None
        gov_result = None
        while choices:
            fixed = [r for r, _ in choices]
            addresses = {r["citation"] for r in fixed}
            s = now()
            variants = packed_options(fixed, [r for r in near if r["citation"] not in addresses])
            t_pack += now() - s
            for n in sorted(prox.keys() & variants.keys(), reverse=True):
                a = packet(base + prox[n])
                b = packet(base + variants[n])
                if a["tokens"] == b["tokens"]:
                    near_result, gov_result, chosen = a, b, [m for _, m in choices]
                    break
            if near_result is not None:
                break
            choices.pop()
        if near_result is None:
            near_result = gov_result = packet(base + prox[max(prox)])
        times["governingPackingMs"] = t_pack / 1e6
        times["matchMs"] = (now() - t - t_pack) / 1e6
        return {"base": base, "nearby": near_result, "governing": gov_result, "relations": chosen}


def build_pair(corpus, question):
    lib = GoverningLibrary(corpus)
    try:
        return lib.pair(question)
    finally:
        lib.close()
