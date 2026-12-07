"""Offer up to four native Office row labels anchored in the literal question; keep all search evidence."""

import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction

from .file_library_mcp import covered
from .native_source_audit import split_cells
from .native_table_citations_mcp import NativeTableCitationServer
from .tabular_library_mcp import TabularServer
from .worksheet_grid_mcp import ENTRY

NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?!\w|\.\d)")
MAX_LABELS = 4


def normalize(value):
    return " ".join(value.casefold().strip().lstrip(".").split())


def score_rows(question, rows):
    """Rank shared literal cells by rarity within the delivered rows. Do not break ambiguous cutoff ties."""
    query = normalize(question)
    numbers = {Decimal(m[0].replace(",", "")) for m in NUMBER.finditer(query)}
    shared = {}
    text_hits = {}
    for key, values in rows.items():
        hits = set()
        eligible = False
        numeric_hits = set()
        for column, value in enumerate(values):
            literal = normalize(value)
            numeric = value.strip().lstrip("$€£").strip()
            if NUMBER.fullmatch(numeric):
                number = Decimal(numeric.replace(",", ""))
                if number in numbers:
                    hits.add(("number", number))
                    numeric_hits.add(number)
                    eligible |= column == 0
            elif len(literal) >= 3 and any(c.isalpha() for c in literal):
                if literal not in text_hits:
                    text_hits[literal] = re.search(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", query) is not None
                if text_hits[literal]:
                    hits.add(("text", literal))
                    eligible = True
        shared[key] = (hits, eligible or len(numeric_hits) >= 2)
    frequency = Counter(hit for hits, _ in shared.values() for hit in hits)
    by_score = defaultdict(list)
    for key, (hits, eligible) in shared.items():
        if eligible:
            by_score[sum(Fraction(1, frequency[h]) for h in hits)].append(key)
    selected = set()
    for rank in sorted(by_score, reverse=True):
        tied = by_score[rank]
        if len(selected) + len(tied) > MAX_LABELS:
            break
        selected.update(tied)
    return selected


class SparseNativeTableCitationServer(NativeTableCitationServer):
    """Other navigation and saved-answer openings preserve the native reader's established behavior."""

    def call(self, name, args):
        if name != "search_passages":
            return super().call(name, args)
        packet = TabularServer.call(self, name, args)
        visible = covered(packet.get("sources", []))
        candidates = {}
        for doc, n in sorted(visible):
            target = self.row_index.get((doc, n))
            if target and all((doc, h) in visible for h in self.bindings[target].headers):
                source = self.owners[doc, n].document.lines[n - 1].rstrip("\r\n")
                if self.profiles[doc][1].get("kind") in {"worksheet", "word"}:
                    cells = split_cells(source)
                else:
                    cells = [json.loads(v) for _, v in ENTRY.findall(source)]
                candidates[doc, n] = cells
        selected = score_rows(args["query"], candidates)
        ids = defaultdict(dict)
        for doc, n in sorted(selected):
            ids[doc][str(n)] = self.row_index[doc, n]
        return {**packet, "rowCitations": self.citation_aliases.map_rows(ids)} if ids else packet
