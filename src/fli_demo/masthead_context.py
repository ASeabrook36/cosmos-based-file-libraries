"""Attach differentiating, original front matter when several documents carry the same authored title."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from .governing_context import GoverningContext
from .source_context import Line

YEAR = re.compile(r"(?<!\d)(?:18|19|20|21)\d{2}(?!\d)")
DAY = re.compile(r"(?<!\d)\d{1,4}[-/.年]\d{1,2}[-/.月]\d{1,4}")
DIVIDER = re.compile(r"\s*(?:[·•│｜]|\s[—–|]\s)\s*")
BODY_END = re.compile(r"[.!?。！？]\s*$")
INITIAL_DATE = re.compile(r"^\d{1,4}(?:[-/.年]|\s+\w+\s+\d)")
NONWORDS = re.compile(r"[^\w]+", re.UNICODE)
SPECIAL_MARKUP = re.compile(r"^(?:[-+*]\s|>\s|`{3}|~{3}|#{1,6}\s|!\[|<)")
# The total supplements still pass through the original UTF-8, wire-size and snippet-count checks.
MAX_FRONT_BYTES = 500
MAX_FRONT_LINES = 4
# Unknown institutional labels still get their own original masthead. Peer joins require positive scope evidence.
INSTITUTION = re.compile(
    r"\b(?:chapter|branch|guild|society|association|office|bureau|department|division|committee|"
    r"circle|cooperative|council|archive|library|station|rooms|museum|institute|institution|"
    r"association|société|chapitre|guilde|institut|instituto|oficina|sucursal|verein|abteilung)\b"
    r"|(?:支部|組合|組織|協會|协会|學會|学会|委員会|分会|分會|研究所|事務所|事務局|資料館)",
    re.I,
)


def normalized(text):
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(NONWORDS.sub(" ", folded).split())


def clean(text):
    return text.strip().strip("*_").strip()


def looks_like_front(text):
    raw = text.strip()
    value = clean(raw)
    if not value or len(value) > 210 or len(value.split()) > 29:
        return False
    styled = len(raw) > 3 and raw[0] in "*_" and raw[-1] == raw[0]
    dated = bool(YEAR.search(value) or DAY.search(value))
    return bool(
        styled or DIVIDER.search(value) or (dated and (not BODY_END.search(value) or INITIAL_DATE.match(value)))
    )


def first_paragraphs(section):
    """Visit at most two short paragraphs in the original title section, stopping at tables or body prose."""
    groups = []
    current = []
    for n in range(section.start + 1, min(section.end, section.start + 10) + 1):
        line = Line(section, n)
        raw = line.text.strip()
        if not raw:
            if current:
                groups.append(current)
                current = []
            if len(groups) == 2:
                break
            continue
        if SPECIAL_MARKUP.match(raw) or raw.startswith("|"):
            break
        current.append(line)
    if current and len(groups) < 2:
        groups.append(current)
    return groups


def front_rows(section):
    groups = first_paragraphs(section)
    if not groups:
        return ()
    selected = []
    for index, group in enumerate(groups):
        short_affiliation = (
            index == 0
            and len(group) == 1
            and INSTITUTION.search(clean(group[0].text))
            and not BODY_END.search(clean(group[0].text))
            and len(groups) == 2
            and any(looks_like_front(x.text) for x in groups[1])
        )
        if (
            len(group) > MAX_FRONT_LINES
            or any(len(clean(x.text)) > 210 for x in group)
            or not (short_affiliation or any(looks_like_front(x.text) for x in group))
        ):
            break
        combined = selected + group
        if len(combined) > MAX_FRONT_LINES or sum(len(line.text.encode()) for line in combined) > MAX_FRONT_BYTES:
            break
        selected = combined
    return tuple(selected)


def identity_witness(front):
    labels = []
    for line in front:
        for raw in DIVIDER.split(clean(line.text)):
            if (
                not raw
                or len(raw) > 110
                or any(c.isdigit() for c in raw)
                or BODY_END.search(raw)
                or not INSTITUTION.search(raw)
            ):
                continue
            labels.append(normalized(raw))
    return tuple(labels)


@dataclass(frozen=True)
class TitledFile:
    title: Line
    front: tuple[Line, ...]
    raw_first: tuple[Line, ...]
    witness: tuple[str, ...]
    sections: frozenset[str]

    @property
    def document(self):
        return self.title.section.document.name


class MastheadContext:
    def __init__(self, local, simple=False):
        self.local = local
        self.governance = GoverningContext(local)
        self.simple = simple
        by_doc = defaultdict(list)
        for section in local.sections.values():
            by_doc[section.document.name].append(section)
        titles = defaultdict(list)
        for sections in by_doc.values():
            title = next((s for s in sections if len(s.path) == 2), None)
            if title is None:
                continue
            heading = normalized(title.path[-1])
            if heading:
                titles[heading].append((title, sections))
        self.files = {}
        self.families = {}
        for members in titles.values():
            if len(members) < 2:
                continue
            copies = []
            for title, sections in members:
                front = front_rows(title)
                first = tuple(x for paragraph in first_paragraphs(title) for x in paragraph)[:2]
                scope = frozenset(normalized(s.path[-1]) for s in sections if len(s.path) > 2)
                copies.append(TitledFile(Line(title, title.start), front, first, identity_witness(front), scope))
            for copy in copies:
                self.files[copy.document] = copy
                self.families[copy.document] = copies

    @staticmethod
    def equivalent(a, b):
        return tuple(normalized(line.text) for line in a) == tuple(normalized(line.text) for line in b)

    def attachments(self, sources, query, *, governing=True):
        original = self.governance.attachments(sources, query, governing=governing)
        if not governing or any(relation.startswith("edition_") for _, relation, _ in original.values()):
            return original
        touched = {s["document"]: s["citation"] for s in reversed(sources) if s["document"] in self.files}
        if not touched:
            return original
        covered = {(s["document"], n) for s in sources for n in range(s["start_line"], s["end_line"] + 1)}
        selected = {}
        direct = []
        for name in dict.fromkeys(s["document"] for s in sources if s["document"] in touched):
            item = self.files[name]
            family = self.families[name]
            if self.simple:
                self.local._add(
                    selected, covered, [item.title, *item.raw_first], "duplicate_title_first_lines", touched[name]
                )
                continue
            if not item.front or all(self.equivalent(item.front, other.front) for other in family):
                continue
            self.local._add(
                selected, covered, [item.title, *item.front], "duplicate_title_source_masthead", touched[name]
            )
            direct.append(item)
        for item in direct:
            if not item.witness:
                continue
            peers = [
                other
                for other in self.families[item.document]
                if other.document != item.document
                and other.witness == item.witness
                and item.sections.intersection(other.sections)
                and not self.equivalent(item.front, other.front)
            ]
            if len(peers) == 1 and peers[0].document not in touched:
                peer = peers[0]
                self.local._add(
                    selected, covered, [peer.title, *peer.front], "same_source_label_masthead", touched[item.document]
                )
        if not selected:
            return original
        grouped = defaultdict(list)
        for line, relation, origin in original.values():
            grouped[relation, origin].append(line)
        for (relation, origin), group in grouped.items():
            self.local._add(selected, covered, group, relation, origin)
        return selected
