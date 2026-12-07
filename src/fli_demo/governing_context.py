"""Join a dated register to distinguishable editions and an explicitly requested row in a sibling edition."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .source_context import GENERIC, Line, phrase, table_cells, words
from .source_context_dates import NAMES, dates

EDITION = r"(?:edition|impression|issue|version|revision|release|printing)"
QUALIFIER = (
    r"(?:first|second|third|fourth|fifth|sixth|[1-9](?:st|nd|rd|th)|original|revised|"
    r"spring|summer|autumn|fall|winter|[A-Z][a-z]{2,}|\d{4})"
)
LEFT_LABEL = re.compile(rf"(?<!\w)({QUALIFIER})\s+(?:[a-z]+\s+)?((?i:{EDITION}))\b")
RIGHT_LABEL = re.compile(rf"\b((?i:{EDITION}))\s+([A-Z]\b|[IVX]{{1,4}}\b|v?\d+(?:\.\d+)*\b)")
NONSPECIFIC = {
    "current",
    "effective",
    "future",
    "governing",
    "handbook",
    "issue",
    "latest",
    "notice",
    "operative",
    "previous",
    "printed",
    "proposed",
    "publication",
    "reference",
    "scheduled",
    "secondhand",
    "superseded",
    "the",
    "this",
    "signed",
    "consolidated",
    "filed",
    "draft",
    "public",
    "adopted",
}
GOVERNING_ROLE = re.compile(r"\b(?:governing|applicable|in force|controlling|operative)\b", re.I)
INSTRUMENT = re.compile(
    r"\b(?:instrument|manual|handbook|policy|procedure|ledger|impression|edition|revision|issue)\b", re.I
)
CLOCK = re.compile(
    r"\b(?:effective|valid|coverage|governing|applicab\w*|scheduled|cutover|from|through|until|window|period)\b", re.I
)
PUBLICATION = re.compile(
    r"\b(?:issued?|publication|published|printed|notice entered|entered on|posting of notice)\b", re.I
)
STATUS = re.compile(r"\b(?:status|standing|adopted|ratified|retired|current|replaced|prospective|withdrawn)\b", re.I)
RULE_LINE = re.compile(
    r"\b(?:choose|governs?|governing|determines?|use the|applies|applicable|from the|selected by)\b", re.I
)
HISTORICAL = re.compile(
    r"\b(?:which (?:issue|edition|version|impression)|historical|cutover|in force|revision|superseded)\b", re.I
)
DATE_COLUMN = re.compile(r"\b(?:date|clock|time|period|day|window|standing|coverage)\b", re.I)
DAY_RANGE = re.compile(rf"\b(\d{{1,2}})\s*[-–—]\s*(\d{{1,2}})\s+({NAMES})\.?\s+(\d{{4}})\b", re.I)
YEAR_RANGE = re.compile(
    rf"\b(\d{{1,2}}\s+(?:{NAMES}))\.?\s+(?:to|through|until|and)\s+(\d{{1,2}}\s+(?:{NAMES}))\.?\s+(\d{{4}})\b", re.I
)
AFTER = re.compile(r"\b(?:from|after|since|onward|onwards|open|or later|starting|at or after)\b", re.I)
BEFORE = re.compile(r"\b(?:through|until|before|earlier|ending)\b", re.I)
TOPIC_STOP = (
    GENERIC
    | NONSPECIFIC
    | set(
        "date time first second third original revised authority active records scheduled applies application "
        "operations original copy filed entry entries table meeting used with under from read includes".split()
    )
)


def descriptors(text):
    labels = []
    for matcher, reverse in ((LEFT_LABEL, False), (RIGHT_LABEL, True)):
        for m in matcher.finditer(text):
            name, kind = (m[2], m[1]) if reverse else (m[1], m[2])
            name = name.casefold()
            if name not in NONSPECIFIC:
                labels.append(((name, kind.casefold()), m.span()))
    return labels


def date_window(header, cell):
    """Read a row's application clock only; dates of publication never select the operative edition."""
    if not CLOCK.search(header) or PUBLICATION.search(header):
        return None
    expanded = DAY_RANGE.sub(r"\1 \3 \4 through \2 \3 \4", cell)
    expanded = YEAR_RANGE.sub(r"\1 \3 through \2 \3", expanded)
    found = dates(expanded)
    if len(found) == 2 and found[0] <= found[1]:
        return found[0], found[1]
    if len(found) != 1:
        return None
    if re.search(r"\b(?:immediately )?before\b", cell, re.I):
        return 0, found[0] - 1
    if BEFORE.search(cell):
        return 0, found[0]
    if re.search(r"\bafter\b", cell, re.I) and not re.search(r"\b(?:at|on) or after\b", cell, re.I):
        return found[0] + 1, 4000000
    if AFTER.search(cell):
        return found[0], 4000000
    return found[0], found[0]


@dataclass(frozen=True)
class Edition:
    file: str
    family: tuple[str, ...]
    label: tuple[str, str]
    title: Line
    masthead: Line
    topic: frozenset[str]


@dataclass(frozen=True)
class RegisterEntry:
    edition: Edition
    row: Line
    header: Line
    clock: Line | None
    window: tuple[int, int] | None


def topics(text):
    return {t for t in words(text) if t not in TOPIC_STOP and len(t) > 2 and not t.isdigit()}


def identify_edition(sections):
    root = next((s for s in sections if len(s.path) == 2), None)
    if not root:
        return None
    title = root.path[-1]
    title_line = Line(root, root.start)
    masthead = title_line
    labels = descriptors(title)
    # An edition can be printed as a short masthead immediately below a shared H1.
    if not labels:
        for n in range(root.start + 1, min(root.end, root.start + 5) + 1):
            sample = Line(root, n)
            if not sample.text.strip():
                continue
            if len(sample.text) > 240 or table_cells(sample.text):
                break
            labels = descriptors(re.split(r"[·;|]", sample.text, maxsplit=1)[0])
            if labels:
                masthead = sample
            break
    if len(labels) != 1:
        return None
    label, span = labels[0]
    stem = title if masthead != title_line else title[: span[0]] + " " + title[span[1] :]
    if not topics(stem):
        return None
    content = " ".join(root.document.lines)
    return Edition(root.document.name, tuple(words(stem)), label, title_line, masthead, frozenset(topics(content)))


def identity_column(headers):
    ranked = []
    for i, text in enumerate(headers):
        if DATE_COLUMN.search(text) or PUBLICATION.search(text):
            continue
        if GOVERNING_ROLE.search(text) and INSTRUMENT.search(text):
            ranked.append((3, i))
        elif INSTRUMENT.search(text):
            ranked.append((2, i))
    if not ranked:
        return None
    best = max(s for s, _ in ranked)
    choices = [i for s, i in ranked if s == best]
    return choices[0] if len(choices) == 1 else None


def original_clock(header):
    for n in range(header.number - 1, max(header.section.start, header.number - 7) - 1, -1):
        line = Line(header.section, n)
        if not line.text.strip():
            continue
        if line.text.lstrip().startswith("#") or len(line.text) > 480:
            return None
        return line if RULE_LINE.search(line.text) else None
    return None


class GoverningContext:
    def __init__(self, local):
        self.local = local
        by_doc = defaultdict(list)
        for section in local.sections.values():
            by_doc[section.document.name].append(section)
        self.families = defaultdict(dict)
        by_key = defaultdict(list)
        for sections in by_doc.values():
            edition = identify_edition(sections)
            if edition is not None:
                by_key[edition.family, edition.label].append(edition)
        for (family, label), editions in by_key.items():
            # An ambiguous edition label within a family cannot authorize a join.
            if len(editions) == 1:
                self.families[family][label] = editions[0]
        # A lone named publication supplies no corroborating contrast between editions.
        self.families = {family: versions for family, versions in self.families.items() if len(versions) > 1}
        self.by_file = {e.file: e for versions in self.families.values() for e in versions.values()}
        self.families_by_label = defaultdict(set)
        for family, editions in self.families.items():
            for label in editions:
                self.families_by_label[label].add(family)
        self.registers = defaultdict(list)
        tables = defaultdict(list)
        for (_, n), header in local.tables.items():
            tables[header.key].append((header, Line(header.section, n)))
        self.key_rows = defaultdict(list)
        for table in tables.values():
            self._index_register(table)
            self._index_lookup_rows(table)

    def _index_register(self, table):
        header = table[0][0]
        columns = table_cells(header.text)
        subject = identity_column(columns)
        if subject is None or not any(
            i != subject and (CLOCK.search(c) or STATUS.search(c)) for i, c in enumerate(columns)
        ):
            return
        clock = original_clock(header)
        context = " ".join([*header.section.path[1:], header.text, clock.text if clock else ""])
        rows = []
        labels = set()
        for _, line in table:
            cells = table_cells(line.text)
            names = {v for v, _ in descriptors(cells[subject])}
            if len(names) == 1:
                label = next(iter(names))
                labels.add(label)
                windows = {w for name, cell in zip(columns, cells, strict=True) if (w := date_window(name, cell))}
                rows.append((line, label, cells[subject], next(iter(windows)) if len(windows) == 1 else None))
        possible = set().union(*(self.families_by_label[label] for label in labels)) if labels else set()
        for line, label, identity, window in rows:
            family_options = self.families_by_label[label]
            named = [f for f in family_options if phrase(f, words(identity))]
            if len(named) == 1:
                target = named[0]
            else:
                # Anonymous "First edition" rows require a contrast set AND an independently supported local topic.
                _, (start, end) = descriptors(identity)[0]
                if named or words(identity[:start] + " " + identity[end:]):
                    continue
                candidates = [
                    f for f in possible if label in self.families[f] and len(labels & self.families[f].keys()) > 1
                ]
                vocabulary = topics(context)
                supported = [
                    f
                    for f in candidates
                    if vocabulary.intersection(f) and len(vocabulary & self.families[f][label].topic) >= 2
                ]
                if len(supported) != 1:
                    continue
                target = supported[0]
            self.registers[target].append(RegisterEntry(self.families[target][label], line, header, clock, window))

    def _index_lookup_rows(self, table):
        header = table[0][0]
        doc = header.section.document.name
        if doc not in self.by_file:
            return
        columns = table_cells(header.text)
        if not columns or DATE_COLUMN.search(columns[0]):
            return
        for _, line in table:
            key = words(table_cells(line.text)[0])
            if key and not all(t.isdigit() for t in key):
                self.key_rows[doc].append((key, header, line))

    def _peer_lookup(self, entry, hits, query):
        # An original sibling row with the same schema, section topic and user-supplied key.
        # A one-character code alone cannot bind two different tables.
        candidates = {}
        qterms = words(query)
        seen = set()
        for section, hit in hits:
            for n in range(hit["start_line"], hit["end_line"] + 1):
                header = self.local.tables.get((section.document.name, n))
                if header:
                    seen.add((tuple(words(header.text)), tuple(words(section.path[-1]))))
        for key, header, row in self.key_rows[entry.edition.file]:
            schema = tuple(words(header.text)), tuple(words(header.section.path[-1]))
            if schema in seen and phrase(key, qterms):
                candidates[row.key] = (len(key), header, row)
        if not candidates:
            return None
        maximum = max(v[0] for v in candidates.values())
        best = [(header, row) for strength, header, row in candidates.values() if strength == maximum]
        return best[0] if len(best) == 1 else None

    def attachments(self, sources, query, *, governing=True):
        old = self.local.attachments(sources, query, governing=governing)
        if not governing or not sources:
            return old
        requested = dates(query)
        if not requested and not HISTORICAL.search(query):
            return old
        covered = {(s["document"], n) for s in sources for n in range(s["start_line"], s["end_line"] + 1)}
        hits = defaultdict(list)
        for source in sources:
            edition = self.by_file.get(source["document"])
            if edition and edition.family in self.registers:
                hits[edition.family].append((self.local.sections[source["reference"]], source))
        if not hits:
            return old
        selected = {}
        for family, matches in hits.items():
            seen_files = {s.document.name for s, _ in matches}
            origin = matches[0][1]["citation"]
            entries = self.registers[family]
            dated_entries = [e for e in entries if e.window and any(e.window[0] <= d <= e.window[1] for d in requested)]
            dated_rows = {e.row.key for e in dated_entries}
            in_window = {e.edition.file for e in dated_entries}
            ranked = sorted(
                entries,
                key=lambda e: (
                    e.row.key not in dated_rows,
                    e.edition.file not in seen_files,
                    e.row.section.document.name,
                    e.row.number,
                ),
            )
            for i, entry in enumerate(ranked[:2]):
                group = [entry.header, entry.row, entry.edition.title, entry.edition.masthead]
                if entry.clock:
                    group.append(entry.clock)
                self.local._add(selected, covered, group, "edition_register_binding", origin)
                # Give an original matching row from a uniquely identified peer priority over the second edition.
                if i == 0 and len(in_window) == 1 and not (in_window & seen_files):
                    peer = self._peer_lookup(entry, matches, query)
                    if peer and all(line.key in selected or line.key in covered for line in (entry.header, entry.row)):
                        self.local._add(selected, covered, list(peer), "edition_corresponding_row", origin)
        if not selected:
            return old
        groups = defaultdict(list)
        for line, relation, origin in old.values():
            groups[relation, origin].append(line)
        for (relation, origin), group in groups.items():
            self.local._add(selected, covered, group, relation, origin)
        return selected
