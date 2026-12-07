"""Serve one authorized, original SQLite table with native semantics and revision-bound receipts."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from demo.library_transfer.sql_table_transfer import prepare
from fli_demo.section_mcp import Server, serve

from . import adapter, grain

OBJECT = {"type": "object"}
TEXT = {"type": "string"}
INT = {"type": "integer"}
TOOLS = {
    "describe_table": ("Read the active table name, source revision and zero-based original columns.", {}, []),
    "calculate_scalar": (
        "Execute a supplied countRows, countNonNull, countDistinct, sum, avg, min or max on the original table. "
        "Filters are ANDed {column,operator,value}. Operators are eq, neq, lt, lte, gt, gte, isNull, notNull.",
        {"expression": OBJECT},
        ["expression"],
    ),
    "inspect_count_grain": (
        "Check whether the requested count could mean matching rows or distinct entities. "
        "Return the labels and revision-bound receipts when a candidate can be identified.",
        {"question": TEXT, "filters": {"type": "array", "items": OBJECT}},
        ["question", "filters"],
    ),
    "open_scalar_receipt": (
        "Reopen original physical row IDs, native predicate truth (1, 0, or SQL NULL), and original typed cells.",
        {"receipt": OBJECT, "offset": INT, "limit": INT},
        ["receipt"],
    ),
}


class ScalarServer(Server):
    def __init__(self, table):
        self.table = table
        self.tools = TOOLS
        self.initialized = self.ready = False

    def compact_result(self, expression):
        r = self.table.calculate(expression)
        value = r["answer"]
        if len(adapter.compact(value)) > 1500:
            value = {"sourceValueOmitted": True, "characters": len(adapter.compact(value))}
        return {
            "value": value,
            "expression": expression,
            "physicalRows": r["rows"],
            "matchingRows": r["matchedRows"],
            "unknownPredicateRows": r["unknownRows"],
            "receipt": {"revision": r["revision"], "expression": expression, "id": r["receiptSHA"]},
        }

    def call(self, name, args):
        _, fields, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - fields.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid arguments")
        if prepare.study.filehash(self.table.path) != self.table.revision:
            raise ValueError("Original source revision changed")
        if name == "describe_table":
            return {"table": self.table.table, "revision": self.table.revision, "columns": self.table.columns}
        try:
            if name == "calculate_scalar":
                return self.compact_result(args["expression"])
            if name == "inspect_count_grain":
                question = args["question"]
                if not isinstance(question, str) or len(question) > 4096:
                    raise ValueError("Expected a short source question")
                filters = args["filters"]
                self.table.clauses(filters)
                choice = grain.describe(self.table, question, filters)
                options = {"matching original records": self.compact_result({"op": "countRows", "filters": filters})}
                if choice["entityColumn"] is not None:
                    col = self.table.columns.index(choice["entityColumn"])
                    options["distinct " + self.table.columns[col]] = self.compact_result(
                        {"op": "countDistinct", "column": col, "filters": filters}
                    )
                return {"status": choice["status"], "singleValue": choice["value"], "interpretations": options}
            marker = args["receipt"]
            if not isinstance(marker, dict) or set(marker) != {"revision", "expression", "id"}:
                raise ValueError("Unrecognized original receipt")
            if marker["revision"] != self.table.revision:
                raise ValueError("Receipt belongs to a different source revision")
            card = self.table.calculate(marker["expression"])
            if marker["id"] != card["receiptSHA"]:
                raise ValueError("Receipt did not verify against its original expression and source")
            limit = args.get("limit", 10)
            if type(limit) is not int or not 1 <= limit <= 25:
                raise ValueError("Page must contain 1–25 rows")
            offset = args.get("offset", 0)
            result = self.table.reopen(card, offset, limit)
            rows = result["rows"]
            while len(rows) > 1 and len(adapter.compact(rows)) > 8000:
                rows.pop()
            if rows and len(adapter.compact(rows)) > 8000:
                raise ValueError("This source row exceeds the response limit; inspect the original SQLite row locally")
            result["nextOffset"] = offset + len(rows) if offset + len(rows) < card["rows"] else None
            return result
        except (OverflowError, sqlite3.Error, TypeError) as error:
            raise ValueError("The native source could not evaluate this scalar expression") from error


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path)
    cli.add_argument("table")
    args = cli.parse_args()
    with closing(adapter.NativeTable.open(args.database, args.table)) as table:
        serve(ScalarServer(table))


if __name__ == "__main__":
    main()
