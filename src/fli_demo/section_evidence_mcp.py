"""Return cited original passages alongside section suggestions in a local MCP library."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from .section_discovery import HITS, STOP, Library
from .section_mcp import DEFAULT_CORPUS, Server, serve

POLICIES = ("hints", "extra_passages", "section_passages")
DEFAULT_REVIEWED = Path("demo/section_discovery/descriptions-reviewed.json")
EXTRA = 2


class SectionEvidenceLibrary(Library):
    """Use the existing frozen indexes for three ways to package a discovery result."""

    def __init__(self, corpus: Path, policy: str, descriptions: Path):
        if policy not in POLICIES:
            raise ValueError("unknown source selection policy")
        self.policy = policy
        super().__init__(corpus, "descriptions", descriptions)
        self.db.execute("CREATE TABLE section_members (row_id INTEGER PRIMARY KEY, reference TEXT NOT NULL)")
        self.db.executemany(
            "INSERT INTO section_members VALUES (?, ?)",
            ((row_id, owner.reference) for row_id, (owner, _, _) in self.passage_rows.items()),
        )
        self.db.execute("CREATE INDEX member_reference ON section_members(reference)")

    def supplementary_rows(self, query: str, cards: list[dict]):
        # Use the primary study's BM25 ordering, tokenization and tie-break for both comparators.
        terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))
        terms = [term for term in terms if term not in STOP] or terms
        if not terms:
            return []
        expr = " OR ".join(f'"{term}"' for term in terms[:64])
        matches = "SELECT rowid FROM passage_index WHERE passage_index MATCH ?"
        order = " ORDER BY bm25(passage_index), rowid LIMIT ?"
        global_rows = [r[0] for r in self.db.execute(matches + order, (expr, HITS + EXTRA))]
        extra = global_rows[HITS:]
        if self.policy == "extra_passages" or not extra:
            return extra

        # Reserve the same number of additional slots in the two source-returning conditions.
        # Exclude initial hits before selecting within a candidate section.
        first = global_rows[:HITS]
        placeholders = ",".join("?" for _ in first)
        scoped = (
            matches
            + (
                f" AND rowid NOT IN ({placeholders})"
                " AND rowid IN (SELECT row_id FROM section_members WHERE reference = ?)"
            )
            + order
        )
        selected = []
        for card in cards:
            match = self.db.execute(scoped, (expr, *first, card["reference"], 1)).fetchone()
            if match:
                selected.append(match[0])
            if len(selected) == len(extra):
                break
        selected.extend(row for row in extra if row not in selected)
        return selected[: len(extra)]

    def search(self, query: str, *, sections: bool = False) -> dict:
        packet = super().search(query, sections=sections)
        if not sections:
            return packet
        cards = packet["sections"]
        ids = [] if self.policy == "hints" else self.supplementary_rows(query, cards)
        sources = [owner.evidence(start, end) for owner, start, end in (self.passage_rows[i] for i in ids)]
        return {"kind": "section_discovery", "sections": cards, "sources": sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--descriptions", type=Path, default=DEFAULT_REVIEWED)
    parser.add_argument("--arm", choices=POLICIES, default="section_passages")
    options = parser.parse_args()
    try:
        server = Server(SectionEvidenceLibrary(options.corpus, options.arm, options.descriptions))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"Cannot open local library: {error}\n")
    desc, props, required = server.tools["find_sections"]
    server.tools["find_sections"] = (
        desc + " When present, sources are separately labelled original passages with citations.",
        props,
        required,
    )
    serve(server)


if __name__ == "__main__":
    main()
