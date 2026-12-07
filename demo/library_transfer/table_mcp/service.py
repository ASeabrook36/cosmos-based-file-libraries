"""Local stdio MCP for ordinary reading and complete calculations over verified flat tables."""

import argparse
import json
import tempfile
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from functools import lru_cache
from pathlib import Path

from demo.library_transfer.capabilities.native_service import OriginalServer, project
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.service import STRING
from demo.library_transfer.verified_table_ops.operation import COMPARE, OP
from fli_demo.section_mcp import serve

from . import receipts
from .sources import tables

COL = {"type": "integer", "minimum": 0, "maximum": 31}
FILTERS = {
    "type": "array",
    "maxItems": 4,
    "items": {
        "type": "object",
        "properties": {
            "column": COL,
            "operator": {"type": "string", "enum": sorted(COMPARE)},
            "value": {"type": "string", "maxLength": 128},
        },
        "required": ["column", "operator", "value"],
        "additionalProperties": False,
    },
}
EXPR = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": sorted(OP)},
        "column": COL,
        "orderBy": COL,
        "filters": FILTERS,
        "rightFilters": FILTERS,
        "index": {"type": "integer", "minimum": 1},
    },
    "required": ["op"],
    "additionalProperties": False,
}


class TableServer(OriginalServer):
    def __init__(self, lib, corpus, originals, metadata):
        super().__init__(lib, corpus, originals, metadata)
        self.by_doc = defaultdict(list)
        self.by_table = {}
        self._memo = lru_cache(maxsize=4)(self._compute)
        for doc, rec in metadata.items():
            source = (originals / rec["file"]).read_bytes()
            for table in tables(doc, rec, self.maps[doc].lines, source):
                if table.id in self.by_table:
                    raise ValueError("Ambiguous source table identity")
                self.by_doc[doc].append(table)
                self.by_table[table.id] = table
        self.tools = dict(self.tools)
        if self.by_table:
            self.tools["calculate_table"] = (
                "Calculate over every original data row in a table advertised by a hit. "
                "Columns are zero-based in displayed order. Predicates are AND. Numeric units must agree. "
                "For difference, left minus right each needs one matched row. nth is one-based. "
                "Check the interpreted expression and retain the receipt.",
                {"table": STRING, "revision": STRING, "expression": EXPR},
                ["table", "revision", "expression"],
            )
            self.tools["open_calculation"] = (
                "Inspect the original headers, row matches including nonmatches, and operands "
                "behind one calculation. Follow nextOffset until null. Native worksheet cell, Word table-row-cell, or "
                "Markdown line plus zero-based Unicode character offsets.",
                {
                    "receipt": STRING,
                    "offset": {"type": "integer", "minimum": 0},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 32},
                },
                ["receipt"],
            )

    def close(self):
        self._memo.cache_clear()
        super().close()

    def _view(self, packet):
        view = super()._view(packet)
        for hit in view["hits"]:
            offered = [
                t.offer()
                for t in self.by_doc[hit["document"]]
                if hit["startLine"] <= t.lines[-1] and hit["endLine"] >= t.lines[0]
            ]
            if offered:
                hit["tableCalculations"] = offered
        return view

    def _check(self, table_id):
        if not isinstance(table_id, str) or table_id not in self.by_table:
            raise ValueError("Unknown original table")
        t = self.by_table[table_id]
        self._current(t.doc, self.engine.digests[t.doc])
        return t

    def _compute(self, ident, raw):
        t = self.by_table[ident]
        plan = json.loads(raw)
        value, proof, sig = receipts.evaluate(t, plan)
        return receipts.compact(t, plan, value, proof, sig), sig, tuple(receipts.proof_events(t, plan, proof))

    def call(self, name, args):
        if name not in ("calculate_table", "open_calculation"):
            return super().call(name, args)
        if not isinstance(args, dict):
            raise ValueError("Expected a tool argument object")
        if name == "calculate_table":
            if set(args) != {"table", "revision", "expression"}:
                raise ValueError("Expected table, original revision and expression")
            t = self._check(args["table"])
            if not isinstance(args["revision"], str) or args["revision"] != t.revision:
                raise ValueError("Stale original table revision")
            plan = args["expression"]
            receipts.validate(t, plan)
            out, _, _ = self._memo(t.id, receipts.wire(plan))
        else:
            if "receipt" not in args or set(args) - {"receipt", "offset", "limit"}:
                raise ValueError("Expected a calculation receipt and optional paging")
            ident, plan, expected = receipts.decode_ref(args["receipt"])
            t = self._check(ident)
            receipts.validate(t, plan)
            calculation, sig, events = self._memo(ident, receipts.wire(plan))
            if expected != sig or args["receipt"] != calculation["receipt"]:
                raise ValueError("Calculation receipt differs from original source or expression")
            out = dict(
                source=calculation["source"], **receipts.page(events, args.get("offset", 0), args.get("limit", 12))
            )
        self._check(t.id)
        return out


@contextmanager
def opened(originals, cache=None):
    root = Path(originals).resolve()
    if not root.is_dir():
        raise ValueError("Expected an original file directory")
    with tempfile.TemporaryDirectory(prefix="library-table-mcp-") as tmp, ExitStack() as cleanup:
        corpus = Path(tmp)
        meta, _ = project(root, corpus)
        if not meta:
            raise ValueError("No readable original files")
        encoder = cleanup.enter_context(DenseEncoder(cache))
        lib = ScopedLibrary(corpus, encoder, {})
        cleanup.callback(lib.close)
        server = TableServer(lib, corpus, root, meta)
        cleanup.callback(server.close)
        yield server


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    args = cli.parse_args()
    with opened(args.originals, args.cache) as server:
        serve(server)
