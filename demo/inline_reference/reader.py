"""Inline a short, uniquely referenced directory entry under the search hit that cites it."""

from __future__ import annotations

import re
from bisect import bisect_right
from itertools import groupby
from urllib.parse import unquote

from demo.reference_follow import compat
from demo.reference_follow import reader as follow

ARMS = ("follow", "inline")
ENTRY_TOKENS = 140
SEARCH_EXTRA_TOKENS = 240


def tools_for(arm):
    if arm not in ARMS:
        raise ValueError("Unknown reader arm")
    return follow.tools_for("follow")


class Library(compat.Library):
    def session(self, arm):
        tools_for(arm)
        return InlineSession(self, "follow") if arm == "inline" else super().session("follow")

    def _unambiguous_source(self, text, owner_id, key):
        # The manual tool can ignore unrelated or unresolved text. Automatic attachment is stricter:
        # every printed code, directory designator and link must be accounted for by this one target.
        for link in follow.LINK.finditer(text):
            parsed = follow.MD_LINK.fullmatch(link.group())
            if not parsed or not parsed[2]:
                return False
            targets = self.anchors.get((unquote(parsed[1]).casefold(), unquote(parsed[2]).casefold()), ())
            if set(targets) != {(owner_id, key)}:
                return False
        for line in follow.LINK.sub(" ", text).splitlines():
            if any(match.group().casefold() != key.casefold() for match in follow.CODE.finditer(line)):
                return False
            start = 0
            for name in self.name_pattern.finditer(line) if self.name_pattern else ():
                prefix = line[start : name.start()]
                if follow.DIRECTORY_WORD.search(prefix) or set(self.directories[follow.normalize(name.group())]) != {
                    owner_id
                }:
                    return False
                # A known title can be the suffix of a longer, unknown named directory.
                if re.search(r"\b[A-Z][\w-]+\s+$", prefix) and not compat.NAME_START.search(prefix):
                    return False
                start = name.end()
            if follow.DIRECTORY_WORD.search(line[start:]):
                return False
        return True

    def attachment(self, hit):
        text = hit.doc.read(hit.start, hit.end)
        pairs = self.references(text)
        if len(pairs) != 1:
            return None
        owner_id, key = pairs[0]
        entries = self.entries.get((owner_id, key.casefold()), ())
        if len(entries) != 1 or not self._unambiguous_source(text, owner_id, key):
            return None
        owner = self.nodes[owner_id]
        entry = entries[0]
        target = self.nodes[entry.node_id]
        # Reuse the manual resolver's exact headings, table headers and entry boundaries.
        packet = self.entry_packet(owner, key, entry, hit.id)
        spans = [(s["start_line"], s["end_line"]) for s in packet["evidence"]]
        boundaries = self.entry_boundaries[target.document_id]
        next_at = bisect_right(boundaries, entry.first)
        end = min(entry.last, boundaries[next_at] - 1) if next_at < len(boundaries) else entry.last
        if spans[-1][1] < end:
            return None
        if sum(self._size(target.doc.read(lo, hi)) for lo, hi in spans) > ENTRY_TOKENS:
            return None
        return owner, key, target, spans


class InlineSession(compat.Session):
    def call(self, name, args):
        packet = super().call(name, args)
        if name != "search":
            return packet
        budget = SEARCH_EXTRA_TOKENS
        rest = packet["view"]
        parts = []
        for result in packet["hits"]:
            hit = self.library.nodes[result["passage_id"]]
            before, original, rest = rest.partition(hit.excerpt(hit.start, hit.end))
            assert original, "Ranked search hit must appear in the structured view"
            parts.extend((before, original))
            attached = self.library.attachment(hit)
            if not attached:
                continue
            owner, code, target, spans = attached
            seen = self.delivered[target.doc.name]
            # Searching has already delivered every original hit, including any later-ranked
            # hit that contains the entry. Breadcrumbs and blanks alone do not justify an attachment.
            lo, hi = spans[-1]
            body = [
                i
                for i in range(lo, hi + 1)
                if target.doc.lines[i - 1].strip() and not target.doc.lines[i - 1].lstrip().startswith("#")
            ]
            if not any(i not in seen for i in body):
                continue
            missing = []
            for lo, hi in spans:
                for present, run in groupby(range(lo, hi + 1), key=seen.__contains__):
                    if not present:
                        indices = list(run)
                        if target.doc.read(indices[0], indices[-1]).strip():
                            missing.append((indices[0], indices[-1]))
            cost = sum(self.library._size(target.doc.read(lo, hi)) for lo, hi in missing)
            if cost > budget:
                continue
            budget -= cost
            parts.append(
                f"\nReferenced entry for {hit.id} ({hit.doc.name}:L{hit.start}-L{hit.end})"
                f" → {owner.path[-1]} / {code}\n"
            )
            parts.append("\n".join(target.excerpt(lo, hi) for lo, hi in missing))
            for lo, hi in missing:
                packet["evidence"].append(target.trace(lo, hi))
                seen.update(range(lo, hi + 1))
        packet["view"] = "".join([*parts, rest])
        return packet
