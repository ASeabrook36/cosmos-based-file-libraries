"""Local exact-key table search with optional typed lookup and original cell labels."""

import argparse
from pathlib import Path

from .section_discovery import QUERY_CHARS
from .section_mcp import DEFAULT_CORPUS, Server, encoded, serve
from .source_context_mcp import SEARCH_DESCRIPTION
from .table_lookup import ExactRows
from .table_search_mcp import TableLibrary

ARMS = ("plain", "context", "row_first", "family")
LOOKUP = {
    "field": {"type": "string", "minLength": 1, "maxLength": 120},
    "value": {"type": "string", "minLength": 1, "maxLength": 100},
    "fiscal_year": {"type": "integer", "minimum": 1000, "maximum": 9999},
    "table": {"type": "string"},
    "offset": {"type": "integer", "minimum": 0},
    "expected_result": {"type": "string"},
}


class FamilyLibrary(TableLibrary):
    def __init__(self, corpus, arm):
        super().__init__(corpus, "row_first" if arm == "family" else arm)
        self.keys = ExactRows(self.row_index) if arm == "family" else None

    def lookup(self, field, value, *, fiscal_year=None, table=None, offset=0, expected_result=None):
        if self.keys is None:
            raise ValueError("Exact table lookup is unavailable")
        return self.keys.lookup(
            field, value, self.context, year=fiscal_year, table=table, offset=offset, expected=expected_result
        )

    def natural(self, query, *, allow_partial=False):
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError("Invalid search query")
        if self.keys and (key := self.keys.key_in_query(query)):
            field, value, year = key
            r = self.lookup(field, value, fiscal_year=year)
            # Unknown year/field and partial answer sets stay eligible for ordinary search.
            if r["match"]["matchedRows"] and (r["match"]["complete"] or allow_partial):
                return r
        return super().packet(query)[0]

    def search(self, query, *, sections=False):
        if sections:
            raise ValueError("Unsupported operation")
        result = self.natural(query)
        return {"kind": result["kind"], "sources": result["sources"]}


class FamilyServer(Server):
    def __init__(self, lib, typed):
        super().__init__(lib)
        _, props, required = self.tools["search_passages"]
        self.tools = {"search_passages": (SEARCH_DESCRIPTION, props, required)}
        self.typed = typed
        if typed:
            self.tools["lookup_rows"] = (
                "Find every matching original table row for one exact printed identifier field and literal value. "
                "Preserve leading zeros. Supply a fiscal_year only when requested. Compare the full set of matching "
                "rows. Pass nextOffset as offset and resultId as expected_result for later pages.",
                LOOKUP,
                ["field", "value"],
            )

    def call(self, name, args):
        if name == "lookup_rows":
            if (
                not self.typed
                or not isinstance(args, dict)
                or set(args) - LOOKUP.keys()
                or not {"field", "value"} <= args.keys()
            ):
                raise ValueError("Invalid exact lookup arguments")
            output = self.library.lookup(**args)
            return {**output, "boundCells": self.library.keys.bound_values(output)}
        if name == "search_passages" and self.typed:
            if not isinstance(args, dict) or set(args) != {"query"}:
                raise ValueError("Invalid search arguments")
            output = self.library.natural(args["query"], allow_partial=True)
            if "match" in output:
                return {**output, "boundCells": self.library.keys.bound_values(output)}
            return output
        return super().call(name, args)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ap.add_argument("--arm", choices=ARMS, default="family")
    ap.add_argument(
        "--typed", action="store_true", help="Expose exact lookup with counts, paging and column-bound values"
    )
    ap.add_argument("--field")
    ap.add_argument("--value")
    ap.add_argument("--fiscal-year", type=int)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--expected-result")
    args = ap.parse_args()
    if (args.typed or args.field) and args.arm != "family":
        ap.error("Typed lookup requires --arm family")
    lib = FamilyLibrary(args.corpus, args.arm)
    if args.field:
        packet = lib.lookup(
            args.field,
            args.value,
            fiscal_year=args.fiscal_year,
            offset=args.offset,
            expected_result=args.expected_result,
        )
        print(encoded({**packet, "boundCells": lib.keys.bound_values(packet)}))
    else:
        serve(FamilyServer(lib, args.typed))


if __name__ == "__main__":
    main()
