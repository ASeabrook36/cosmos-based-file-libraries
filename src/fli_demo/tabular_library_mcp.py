"""Local indexed search with opt-in exact matching against printed flat worksheet fields."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from openpyxl.utils import get_column_letter

from .file_library_mcp import covered
from .flat_tabular_rows import NEGATION, NativeRows, years_in
from .indexed_library_mcp import MAX_ADDITION_BYTES, MAX_ADDITION_RANGES, MAX_MATCHES, POLICY, IndexedServer, grouped
from .section_mcp import encoded, serve
from .table_lookup import LITERAL, normal

MODES = ("indexed", "tabular")
CONTAINER = r"(?:workbooks?|worksheets?|spreadsheets?|tables?|files?|columns?|fields?|registers?)"
OTHER_ID = re.compile(
    r"\b(?:vouchers?|invoices?|tickets?|receipts?|badges?|employees?|purchase orders?|account numbers?|"
    r"confirmation numbers?|telephone|serial numbers?|transaction (?:numbers?|ids?)|excel (?:serial|date)|"
    r"check numbers?|julian dates?|date (?:field|column|code)|day counts?)\b",
    re.I,
)
MONEY = (
    r"(?:currenc(?:y|ies)|prices?|charges?|amounts?|dollars?|euros?|pounds?|cents?|usd|gbp|eur|"
    r"payments?|costs?|fees?|balances?|totals?|percent(?:ages?)?)"
)
PRICE_BEFORE = re.compile(r"(?:[$€£¥]\s*|\b" + MONEY + r"\s+(?:(?:is|of|for|at|equals?)\s+)?)$", re.I)
UNITS = re.compile(
    r"\s*(?:[$€£¥%]|(?:days?|miles?|kilomet(?:er|re)s?|people|units?|cases?|items?|pieces?|rows|transactions?)\b|"
    + MONEY
    + r"\b)",
    re.I,
)
POSITIVE = re.compile(
    r"\b(?:for|under|matching|look\s+up|search\s+for|entry|row|record|identifier|key|value)\s*[:=#]?\s*['\"`]?\s*$",
    re.I,
)
POSTAL = {"zip", "zipcode", "postalcode", "postcode"}
POSTAL_ALIASES = ("zip", "zip code", "postal code", "postcode", "zipcode")
FIVE = re.compile(r"(?<!\w)[0-9]{5}(?!\w)")
OTHER_YEAR = re.compile(r"(?:fy['’-]?)?(?:19|20|21)\d{2}")


def container_aliases(native, server):
    if not server.keys:
        return []
    available = {normal(h) for sheet in native.sheets.values() for h in sheet.labels} & server.keys.fields
    postal = frozenset(f for f in available if f.replace(" ", "") in POSTAL)
    groups = {alias: frozenset({f}) for alias, f in server.aliases.items() if f in available - postal}
    if postal:
        groups.update(dict.fromkeys(POSTAL_ALIASES, postal))
    patterns = []
    for alias, fields in groups.items():
        term = r"(?<!\w)" + re.escape(alias).replace(r"\ ", r"[\s_-]+") + r"s?(?!\w)"
        source = term + r"\s+" + CONTAINER + r"\b"
        label = r"\b" + CONTAINER + r"\s+(?:(?:labeled|labelled|named|called|keyed by|for)\s+)?['\"`]?" + term
        patterns.append((re.compile(source + "|" + label), fields, fields == postal))
    return patterns


def literal_candidate(query, fields, postal, server):
    if postal:
        candidates = FIVE.findall(query)
    else:
        candidates = [
            t
            for t in LITERAL.findall(query)
            if len(t) >= 4 and any(c.isdecimal() for c in t) and not OTHER_YEAR.fullmatch(t)
        ]
    if len(candidates) != 1:
        return None
    value = candidates.pop()
    if not fields.intersection(server.keys.names.get(value, ())):
        return None
    if not postal and re.fullmatch(r"(?:19|20|21)\d{6}|\d+[./]\d+(?:[./]\d+)?", value):
        return None
    return value


def separated_key(query, server):
    """Require a named field or workbook and an independently bound value within the same clause."""
    if OTHER_ID.search(query) or POLICY.search(query) or NEGATION.search(query):
        return None
    found = set()
    q = normal(query)
    for clause in re.split(r"[?;!\n]|\.(?=\s+[A-Z])", query):
        clause = normal(clause)
        for marker, fields, postal in server.bound_fields:
            if not marker.search(clause):
                continue
            value = literal_candidate(q, fields, postal, server)
            if value is None:
                continue
            for m in re.finditer(r"(?<!\w)" + re.escape(value) + r"(?!\w)", clause):
                before, after = clause[: m.start()], clause[m.end() :]
                if re.search(r"[\w./+%@-]$", before) or re.match(r"[\w/%+@-]|[.,:]\d", after):
                    continue
                if PRICE_BEFORE.search(before) or UNITS.match(after):
                    continue
                if POSITIVE.search(before) or re.match(r"\s*['\"`]?\s+(?:row|entry|record)\b", after):
                    found.add((fields, value))
    return next(iter(found)) if len(found) == 1 else None


class TabularServer(IndexedServer):
    def __init__(self, corpus, mode="tabular", max_calls=None):
        if mode not in MODES:
            raise ValueError("Unknown flat worksheet reader mode")
        super().__init__(Path(corpus), "indexed", max_calls)
        self.native_rows = NativeRows(self) if mode == "tabular" else None
        self.bound_fields = container_aliases(self.native_rows, self) if self.native_rows else []

    def _local_context(self, query):
        packet = super()._local_context(query)
        if not self.native_rows or not self.native_rows.sheets or "indexedRows" in packet:
            return packet
        named = self.native_rows.named_books(query)
        years = years_in(query)
        if named is None or len(years) > 4 or (OTHER_ID.search(query) and re.search(r"\d{5}", query)):
            return packet
        key = separated_key(query, self)
        if key:
            positions = self.native_rows.by_key(self.keys, *key, named)
            selector = {"kind": "printed_flat_identifier", "fields": sorted(key[0]), "value": key[1]}
        else:
            positions = self.native_rows.by_locality(query, named, years)
            selector = {"kind": "printed_flat_locality"}
        if not positions:
            return packet
        rows = self.native_rows.scoped(positions, years)
        if not 0 < len(rows) <= MAX_MATCHES:
            return packet
        coords, entries = set(), []
        for sheet, line in rows:
            native, left, right = sheet.geometry(line)
            coords.update((sheet.name, n) for n in (*sheet.preamble, line))
            entries.append(
                {
                    "rowCitation": f"{sheet.name}:L{line}-L{line}",
                    "columnsCitation": f"{sheet.name}:L{sheet.header}-L{sheet.header}",
                    "workbook": sheet.profile["file"],
                    "worksheet": sheet.profile["sheet"],
                    "originalSHA256": sheet.profile["sourceSHA256"],
                    "nativeRange": f"{get_column_letter(left)}{native}:{get_column_letter(right)}{native}",
                    "selection": sheet.profile["selection"],
                    **(
                        {
                            "projectedNativeRows": sheet.profile["selectedRows"],
                            "availableNativeRows": sheet.profile["availableRows"],
                        }
                        if sheet.profile["selection"] != "complete"
                        else {}
                    ),
                }
            )
        sources = grouped(self.owners, coords - covered(packet["sources"]))
        metadata = {
            **selector,
            "scope": "matching rows in this library's projected flat worksheets",
            "fiscalYears": sorted(years),
            "matchedRows": len(rows),
            "includedRows": len(rows),
            "rows": entries,
        }
        if (
            len(sources) > MAX_ADDITION_RANGES
            or len(encoded({"sources": sources, "indexedRows": metadata}).encode()) > MAX_ADDITION_BYTES
        ):
            return packet
        return {**packet, "sources": [*packet["sources"], *sources], "indexedRows": metadata}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--mode", choices=MODES, default="tabular")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--request", type=json.loads)
    args = parser.parse_args()
    try:
        server = TabularServer(args.corpus, args.mode, args.max_calls)
        if args.list:
            print(encoded(server.tool_list()))
        elif args.request is not None:
            for item in args.request:
                print(encoded(server.call(item["name"], item["arguments"])))
        else:
            serve(server)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
