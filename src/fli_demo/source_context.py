"""Resolve original heading, table and governing-register lines around ranked Markdown passages."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .section_discovery import STOP, Section
from .section_links_mcp import MD_LINK, codes
from .section_mcp import encoded
from .source_context_dates import dates, interval, proximity

# Counts are in addition to the unchanged ranked passages. The wire cap includes
# line coordinates, citation, revisioned reference and heading path on every extra.
MAX_EXTRA_BYTES = 4800
MAX_EXTRA_TEXT_BYTES = 1600
MAX_EXTRA_RANGES = 10
MAX_AUTHORITY_ROWS = 4

AUTHORITY_HEADER = re.compile(
    r"\b(?:effective|applicab\w*|applies|valid(?:ity)?|in force|operative|status|cutover|"
    r"from|through|until|clock|commenc\w*|expir\w*|inclusive|supersed\w*)\b",
    re.I,
)
DATE = re.compile(r"\b(?:1[89]|20|21)\d\d\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2}\b")
AUTHORITY_STATEMENT = re.compile(
    r"\b(?:takes? effect|effective|in force|applies? (?:from|on|only|to|through|until)|"
    r"supersedes?|ceases? to apply|enter(?:s|ed)? into force|valid (?:from|on|through|until)|"
    r"withdrawn|adopted|revoked|consultation only|never adopted|no effective date)\b",
    re.I,
)
AUTHORITY_SECTION = re.compile(
    r"\b(?:applicability|effective|editions?|versions?|revisions?|register|calendar|status|"
    r"commencement|cutoff|cutover|validity|when .* applies|scope and dates)\b",
    re.I,
)
IDENTITY_HEADER = re.compile(
    r"\b(?:document|instrument|entry|edition|rule|notice|paper|policy|code|reference|item)\b", re.I
)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
GENERIC = frozenset(
    "amendment appendix article book bulletin circular clause document edition entry file guide handbook "
    "issue manual notice number operating paper plan policy procedure program programme provision reference "
    "register revision rule schedule section standard supplement table terms trial version".split()
)
STATUS_WORDS = frozenset(
    "approved adopted draft proposed signed standing operative current superseded earlier new".split()
)
ALIASES = {"ed": "edition", "rev": "revision", "ver": "version", "1st": "first", "2nd": "second", "3rd": "third"}


def words(value):
    return tuple(
        ALIASES.get(w.casefold(), w.casefold())
        for w in WORD.findall(value)
        if w.casefold() not in STOP or (len(w) == 1 and w.isupper())
    )


def phrase(tokens, container):
    return " " + " ".join(tokens) + " " in " " + " ".join(container) + " "


def table_cells(line):
    """GFM-style pipe rows. An escaped pipe stays inside its cell."""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith(r"\|"):
        line = line[:-1]
    cells = re.split(r"(?<!\\)\|", line)
    return tuple(c.strip() for c in cells) if len(cells) >= 2 else ()


@dataclass(frozen=True)
class Line:
    section: Section
    number: int

    @property
    def key(self):
        return self.section.document.name, self.number

    @property
    def text(self):
        return self.section.document.lines[self.number - 1]


@dataclass(frozen=True)
class Rule:
    line: Line
    header: Line | None
    subject: tuple[str, ...]
    labels: frozenset[str]
    links: frozenset[str]
    local_declaration: bool = False
    bounds: tuple[int | None, int | None] = (None, None)
    scope: str = ""


def source_groups(selected, covered):
    """Combine adjacent requested lines within one section, preserving their original source."""
    grouped = []
    for line, relation, origin in sorted(selected.values(), key=lambda item: item[0].key):
        previous = grouped[-1] if grouped else None
        if previous and previous[0].section.reference == line.section.reference:
            last = previous[1]
            blank = line.section.document.lines[last : line.number - 1]
            crossing = range(last + 1, line.number)
            if (
                len(blank) <= 2
                and all(re.fullmatch(r"[\s|:\-]*", s) for s in blank)
                and not any((line.key[0], n) in covered for n in crossing)
            ):
                previous[1] = line.number
                previous[2].append((line.number, relation, origin))
                continue
        grouped.append([line, line.number, [(line.number, relation, origin)]])
    return grouped


class SourceContext:
    def __init__(self, sections):
        self.sections = {s.reference: s for s in sections}
        self.ancestry = {}
        self.tables = {}
        self.rules = []
        self.postings = defaultdict(set)
        self.per_file = defaultdict(set)
        self.subject_scopes = defaultdict(set)
        self.term_documents = defaultdict(set)
        self.table_rules = defaultdict(lambda: defaultdict(set))
        self.same_subject = defaultdict(set)
        self.row_rule = {}
        self.fenced = set()
        by_file = defaultdict(list)
        for section in sections:
            by_file[section.document.name].append(section)
        for filename, doc_sections in by_file.items():
            ancestors = []
            for section in sorted(doc_sections, key=lambda s: s.start):
                if section.node != "n0":
                    # The first element of a parsed heading path is the synthetic filename.
                    ancestors = ancestors[: len(section.path) - 2]
                    ancestors.append(Line(section, section.start))
                self.ancestry[section.reference] = tuple(ancestors)
                for label in section.path[1:]:
                    for token in words(label):
                        self.term_documents[token].add(filename)
                self._index_section(section)

    def _rule(self, line, header, subject, local=False, bounds=(None, None), scope=""):
        # Keep the text of a Markdown link's label as its name, and its filename as
        # a separate explicit binding. URLs and directory traversal do not bind.
        labels = frozenset(code.casefold() for code in codes(subject))
        links = frozenset(m[1] for m in MD_LINK.finditer(line.text))
        subject = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", subject)
        rule = Rule(line, header, words(subject), labels, links, local, bounds, scope)
        if not rule.subject:
            return
        index = len(self.rules)
        self.rules.append(rule)
        for term in {*rule.subject, *rule.labels, *rule.links}:
            self.postings[term].add(index)
        if local:
            self.per_file[line.section.document.name].add(index)
        if header is not None:
            self.same_subject[header.key, rule.subject].add(index)
            for key in {rule.subject[-1], *rule.labels}:
                self.table_rules[header.key][key].add(index)
            self.row_rule[line.key] = index
        self.subject_scopes[rule.subject].add(line.section.reference)

    def _index_section(self, section):
        lines = section.document.lines
        active_header = None
        header_cells = ()
        identity = 0
        governance = False
        fence = None
        for n in range(section.start, section.end + 1):
            line = Line(section, n)
            text = line.text.rstrip("\r\n")
            marker = FENCE.match(text)
            if fence:
                self.fenced.add(line.key)
                if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                    fence = None
                continue
            if marker:
                self.fenced.add(line.key)
                active_header = None
                fence = marker[1]
                continue
            cells = table_cells(text)
            if cells and n < section.end:
                nxt = table_cells(lines[n])
                if len(nxt) == len(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in nxt):
                    active_header, header_cells = line, cells
                    identity = next((i for i, c in enumerate(cells) if IDENTITY_HEADER.search(c)), 0)
                    governance = any(AUTHORITY_HEADER.search(c) for c in cells)
                    continue
            if active_header and len(cells) == len(header_cells):
                if n > active_header.number + 1:
                    self.tables[line.key] = active_header
                    if governance:
                        self._rule(
                            line,
                            active_header,
                            cells[identity],
                            bounds=interval(header_cells, cells),
                            scope=" ".join(c for i, c in enumerate(cells) if i != identity),
                        )
                continue
            active_header = None
            # Local effective-date declarations may be in front matter or prose.
            # A date on an ordinary example, meeting or receipt is insufficient.
            if cells or not AUTHORITY_STATEMENT.search(text):
                continue
            label = section.path[-1]
            scoped = len(section.path) <= 2 or AUTHORITY_SECTION.search(label)
            if not scoped and not re.match(r"^\s*[*_]*(?:effective|valid from|in force|supersedes)\b", text, re.I):
                continue
            if not DATE.search(text) and not re.search(r"not adopted|no effective date|consultation only", text, re.I):
                continue
            self._rule(line, None, label, local=True)

    def _relation(self, rule, section, headings, body, body_codes, query_tokens):
        docname = section.document.name
        register_name = rule.line.section.document.name
        if rule.local_declaration and register_name == docname:
            # A document-level or specifically named validity declaration can qualify
            # other sections. A sibling's scope statement cannot qualify the whole file.
            target = rule.line.section
            if len(target.path) <= 2 or section.path[: len(target.path)] == target.path:
                return 100, "local_effective_statement"
            if (
                AUTHORITY_SECTION.fullmatch(target.path[-1].strip())
                and target.path[:-1] == section.path[: len(target.path) - 1]
            ):
                return 95, "local_effective_statement"
        if docname in rule.links:
            return 110, "register_links_to_source"
        # A row cannot use its own text as a cross-reference. Headers for local
        # table hits have already been resolved from physical coordinates.
        if rule.line.section.reference == section.reference:
            return None
        subject = set(rule.subject)
        heading_set = set(headings)
        useful = subject - GENERIC - STATUS_WORDS
        eligible = any(len(w) > 2 for w in useful) or len(subject) >= 2
        head_codes = {code.casefold() for code in codes(" ".join(section.path[1:]))}
        if rule.labels & head_codes:
            strength, kind = 90, "identifier_in_heading"
        elif eligible and len(rule.subject) >= 2 and phrase(rule.subject, headings):
            strength, kind = 86, "register_subject_in_heading"
        elif eligible and subject <= heading_set:
            strength, kind = 82, "register_subject_in_heading"
        elif len(rule.subject) >= 2 and useful and phrase(rule.subject, body):
            strength, kind = 72, "register_subject_in_passage"
        elif rule.labels & body_codes:
            strength, kind = 67, "identifier_in_passage"
        elif rule.labels:
            # A register may print both a code and a name. A document may use the name alone.
            named = tuple(w for w in rule.subject if all(w not in words(label) for label in rule.labels))
            if len(set(named) - GENERIC - STATUS_WORDS) < 2 or not (phrase(named, headings) or phrase(named, body)):
                return None
            strength, kind = 65, "printed_alias"
        elif useful and useful <= heading_set and subject & GENERIC & heading_set:
            # Names often insert formatting terms ("edition C", "revision 4").
            # Require all distinguishing words, including every edition token.
            strength, kind = 64, "register_name_and_qualifier"
        else:
            return None
        if not useful and not rule.labels:
            return None
        # Resolve duplicate register subjects only with words specific to this
        # register's scope. Returning the first same-named policy in another
        # library section would silently bind the wrong clock.
        scopes = self.subject_scopes[rule.subject]
        scope_bonus = 0
        if len(scopes) > 1:
            path = set(words(" ".join(rule.line.section.path[1:])))
            other_paths = set()
            for ref in scopes - {rule.line.section.reference}:
                other_paths.update(words(" ".join(self.sections[ref].path[1:])))
            distinct = path - other_paths - GENERIC - STATUS_WORDS
            if docname != register_name and not (distinct & (heading_set | query_tokens)):
                return None
            scope_bonus = 5
        # Very common single-word titles (e.g., "Overview") are not identities.
        if len(subject) == 1 and not rule.labels and len(self.term_documents[next(iter(subject))]) > 1:
            return None
        return strength + scope_bonus + min(4, len(useful & query_tokens)), kind

    def _table_dependencies(self, rule):
        # A clock or scope cell can name a prerequisite row in its own table.
        scope = rule.scope
        scope_tokens = words(scope)
        scope_words = set(scope_tokens)
        scope_codes = {c.casefold() for c in codes(scope)}
        candidates = set()
        for key in scope_words | scope_codes:
            candidates.update(self.table_rules[rule.header.key].get(key, ()))
        for i in sorted(candidates):
            other = self.rules[i]
            if rule is other:
                continue
            if scope_codes & other.labels or (len(other.subject) >= 2 and phrase(other.subject, scope_tokens)):
                yield i
                continue
            suffix = other.subject[-1]
            # A single-letter edition must also be tied to its document class.
            if (
                len(suffix) == 1
                and suffix in scope_words
                and any(w in scope_words or w + "s" in scope_words for w in other.subject[:-1] if len(w) >= 4)
            ):
                yield i

    def attachments(self, sources, query, *, governing=True):
        covered = {(s["document"], n) for s in sources for n in range(s["start_line"], s["end_line"] + 1)}
        selected = {}
        query_tokens = set(words(query))
        query_dates = dates(query)
        matches = {}
        for rank, hit in enumerate(sources):
            section = self.sections[hit["reference"]]
            source = hit["citation"]
            for h in self.ancestry[section.reference]:
                self._add(selected, covered, [h], "source_heading", source)
            headers = {}
            for n in range(hit["start_line"], hit["end_line"] + 1):
                h = self.tables.get((hit["document"], n))
                if h:
                    headers[h.key] = h
            for h in headers.values():
                self._add(selected, covered, [h], "table_columns", source)
            if not governing:
                continue
            for n in range(hit["start_line"], hit["end_line"] + 1):
                index = self.row_rule.get((hit["document"], n))
                if index is not None:
                    seed_rule = self.rules[index]
                    linked = [(i, "register_prerequisite") for i in self._table_dependencies(seed_rule)]
                    if query_dates:
                        linked += [
                            (i, "same_subject_date_row")
                            for i in self.same_subject[seed_rule.header.key, seed_rule.subject]
                            if proximity(self.rules[i].bounds, query_dates)[0] == 0
                        ]
                    for i, reason in linked:
                        other = self.rules[i]
                        if other.line.key not in covered:
                            priority = (
                                -96,
                                proximity(other.bounds, query_dates),
                                rank,
                                other.line.section.document.name,
                                other.line.number,
                            )
                            if i not in matches or priority < matches[i][0]:
                                matches[i] = (priority, other, reason, source)
            heading = words(" ".join(section.path[1:]))
            # Cells in one register can mention many unrelated instruments. Use
            # narrative lines as pointers; never start another join from other rows.
            narrative = " ".join(
                section.document.lines[n - 1]
                for n in range(hit["start_line"], hit["end_line"] + 1)
                if (hit["document"], n) not in self.tables and (hit["document"], n) not in self.fenced
            )
            body, body_codes = words(narrative), {c.casefold() for c in codes(narrative)}
            ids = set(self.per_file[hit["document"]])
            for key in {*heading, *body, *body_codes, hit["document"]}:
                ids.update(self.postings.get(key, ()))
            for index in sorted(ids):
                rule = self.rules[index]
                if rule.line.key in covered:
                    continue
                related = self._relation(rule, section, heading, body, body_codes, query_tokens)
                if related:
                    strength, kind = related
                    priority = (
                        -strength,
                        proximity(rule.bounds, query_dates),
                        rank,
                        rule.line.section.document.name,
                        rule.line.number,
                    )
                    if index not in matches or priority < matches[index][0]:
                        matches[index] = (priority, rule, kind, source)

        accepted = 0
        for _, rule, kind, source in sorted(matches.values(), key=lambda m: m[0]):
            # A selected register row is only usable with its own original columns.
            group = [*self.ancestry[rule.line.section.reference]]
            if rule.header:
                group.append(rule.header)
            group.append(rule.line)
            if self._add(selected, covered, group, kind, source):
                accepted += 1
            if accepted >= MAX_AUTHORITY_ROWS:
                break
        return selected

    @staticmethod
    def _add(selected, covered, group, kind, origin):
        pending = {
            line.key: (line, kind, origin) for line in group if line.key not in covered and line.key not in selected
        }
        if not pending:
            return False
        combined = {**selected, **pending}
        groups = source_groups(combined, covered)
        if len(groups) > MAX_EXTRA_RANGES:
            return False
        rows = [line.section.evidence(line.number, end) for line, end, _ in groups]
        if sum(len(row["text"].encode()) for row in rows) > MAX_EXTRA_TEXT_BYTES:
            return False
        if sum(len(encoded(row).encode()) + 1 for row in rows) > MAX_EXTRA_BYTES:
            return False
        selected.update(pending)
        return True
