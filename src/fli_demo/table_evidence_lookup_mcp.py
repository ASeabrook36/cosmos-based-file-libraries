"""A compact-citation MCP reader with explicit lookup of printed table cells.

Serve with python -m fli_demo.table_evidence_lookup_mcp --corpus DIRECTORY.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from .compact_table_citations_mcp import CompactRowServer, fingerprint
from .section_mcp import encoded, serve
from .source_context import table_cells
from .table_lookup import PAGE_ROWS

MAX_SOURCE_BYTES = 12000
LOOKUP_HELP = (
    "Find original table rows by exact printed cell values. Each filter names one printed column and one to eight "
    "alternative string values. All filters must match the same row. Copy identifiers including case, leading zeros "
    "and units. Optionally scope to a document filename and its table's header_line. A result counts matching "
    "rows only in indexed flat Markdown tables with all requested columns. Read status and complete before claiming "
    "absence or exhaustiveness. For more matches repeat the same filters and scope with nextOffset as offset and "
    "resultId as expected_result."
)
VALUE = {"type": "string", "maxLength": 256}
FILTER = {
    "type": "object",
    "properties": {
        "field": {"type": "string", "minLength": 1, "maxLength": 160},
        "values": {"type": "array", "items": VALUE, "minItems": 1, "maxItems": 8},
    },
    "required": ["field", "values"],
    "additionalProperties": False,
}
PROPS = {
    "filters": {"type": "array", "items": FILTER, "minItems": 1, "maxItems": 4},
    "document": {"type": "string", "minLength": 1, "maxLength": 512},
    "header_line": {"type": "integer", "minimum": 1},
    "offset": {"type": "integer", "minimum": 0},
    "expected_result": {"type": "string", "minLength": 64, "maxLength": 64},
}
SCOPE = (
    "Rows of recognized, nonempty, flat Markdown tables with unique nonempty column names in this library "
    "snapshot. Counts cover only tables in the requested scope containing every filter field. Native worksheet "
    "projections, repeated/blank headers, malformed rows, prose and unprojected source records are outside scope."
)


def filters_for(args):
    if not isinstance(args, dict) or set(args) - PROPS.keys() or "filters" not in args:
        raise ValueError("Supply filters and only the advertised optional arguments")
    filters = args["filters"]
    if not isinstance(filters, list) or not 1 <= len(filters) <= 4:
        raise ValueError("Supply one to four filters")
    result = {}
    for item in filters:
        if not isinstance(item, dict) or set(item) != {"field", "values"}:
            raise ValueError("Each filter needs field and values")
        field, values = item["field"], item["values"]
        if not isinstance(field, str) or not field.strip() or len(field) > 160:
            raise ValueError("Supply the printed column name (up to 160 characters)")
        if not isinstance(values, list) or not 1 <= len(values) <= 8:
            raise ValueError("Supply one to eight string values for each field")
        if not all(isinstance(v, str) and len(v) <= 256 for v in values):
            raise ValueError("Supply exact printed strings of at most 256 characters")
        key = field.strip().casefold()
        if key in result:
            raise ValueError("Put alternatives for the same field in a single values list")
        result[key] = sorted(set(values))
    if "document" in args and not (isinstance(args["document"], str) and 0 < len(args["document"]) <= 512):
        raise ValueError("Supply a document filename")
    if "header_line" in args and (
        "document" not in args or type(args["header_line"]) is not int or args["header_line"] < 1
    ):
        raise ValueError("A positive header_line requires its document")
    if type(args.get("offset", 0)) is not int or args.get("offset", 0) < 0:
        raise ValueError("Invalid lookup offset")
    if "expected_result" in args and not (
        isinstance(args["expected_result"], str) and len(args["expected_result"]) == 64
    ):
        raise ValueError("Invalid result ID")
    return result


class TableEvidenceServer(CompactRowServer):
    def __init__(self, corpus, max_calls=None, *, library_id=None):
        super().__init__(corpus, max_calls=max_calls, library_id=library_id)
        self.tools["lookup_table_rows"] = (LOOKUP_HELP, PROPS, ["filters"])
        self.table_fields = {}
        self.postings = defaultdict(set)
        self.recognized_tables = {h.key for h in self.local.tables.values()}
        if self.keys:
            for line, header in self.keys.index.rows.values():
                if line.key not in self.row_index:
                    continue
                if header.key not in self.table_fields:
                    self.table_fields[header.key] = {
                        name.casefold(): name for name in self.keys.index.headers[header.key]
                    }
                for field, value in zip(self.table_fields[header.key], table_cells(line.text), strict=True):
                    self.postings[field, value].add(line.key)

    def lookup(self, args):
        filters = filters_for(args)
        document, header = args.get("document"), args.get("header_line")
        offset = args.get("offset", 0)
        scope = {
            k for k in self.recognized_tables if (not document or k[0] == document) and (not header or k[1] == header)
        }
        eligible = [k for k in scope if k in self.table_fields]
        compatible = {k for k in eligible if filters.keys() <= self.table_fields[k].keys()}
        match = {
            "scope": SCOPE,
            "document": document,
            "headerLine": header,
            "recognizedTables": len(scope),
            "eligibleTables": len(eligible),
            "tablesWithAllFields": len(compatible),
            "matchedRows": None,
            "includedRows": 0,
            "offset": offset,
            "rowLimit": PAGE_ROWS,
            "sourceByteLimit": MAX_SOURCE_BYTES,
            "nextOffset": None,
            "complete": False,
        }
        result = {"kind": "table_row_lookup", "match": match, "sources": []}
        if not compatible:
            fields = sorted({name for k in eligible for name in self.table_fields[k].values()})
            unknown = sorted(filters.keys() - {f.casefold() for f in fields})
            if document and document not in self.doc_keys:
                status = "unknown_document"
            elif header and not scope:
                status = "unknown_table"
            elif not eligible:
                status = "no_eligible_tables"
            else:
                status = "unknown_field" if unknown else "no_common_table"
            match.update(status=status, unrecognizedFields=unknown, availableFieldCount=len(fields))
            match["availableFields"] = [f for f in fields if len(f) <= 160][:24]
            return result

        hits = [
            set().union(*(self.postings.get((field, value), ()) for value in values))
            for field, values in filters.items()
        ]
        keys = sorted(key for key in set.intersection(*hits) if self.local.tables[key].key in compatible)
        result_id = fingerprint([self.library_id, self.snapshot, document, header, filters])
        if (offset or "expected_result" in args) and args.get("expected_result") != result_id:
            raise ValueError("Continuation requires the original resultId for these fields and scope")
        if offset > len(keys):
            raise ValueError("Offset exceeds the number of matching rows")
        match.update(resultId=result_id, status="matches" if keys else "no_matches", matchedRows=len(keys))
        labels = defaultdict(dict)
        sources = {}
        used = 0
        cursor = offset
        entries = []
        oversized = 0
        for key in keys[offset : offset + PAGE_ROWS]:
            head = self.local.tables[key].key
            new = {p: self.owners[p].evidence(p[1], p[1]) for p in (head, key) if p not in sources}
            size = sum(len(encoded(s).encode()) for s in new.values())
            if size > MAX_SOURCE_BYTES - used:
                if used:
                    break
                # Never emit a truncated row as evidence. Advance past an unrepresentable pair.
                oversized += 1
                cursor += 1
                continue
            sources.update(new)
            used += size
            doc, n = key
            labels[doc][str(n)] = self.citation_aliases.issue(self.target(doc, n))
            entries.append({"document": doc, "headerLine": head[1], "rowLine": n})
            cursor += 1
        result["sources"] = [sources[k] for k in sorted(sources)]
        if labels:
            result["rowCitations"] = dict(labels)
        match.update(
            includedRows=len(entries),
            complete=offset == 0 and len(entries) == len(keys),
            nextOffset=cursor if cursor < len(keys) else None,
            oversizedRowsSkipped=oversized,
            rows=entries,
        )
        return result

    def call(self, name, args):
        if name != "lookup_table_rows":
            return super().call(name, args)
        if self.remaining == 0:
            raise ValueError("Retrieval allowance reached")
        packet = self.lookup(args)
        if self.remaining is not None:
            self.remaining -= 1
        return packet


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--library-id")
    args = cli.parse_args()
    serve(TableEvidenceServer(args.corpus, library_id=args.library_id))


if __name__ == "__main__":
    main()
