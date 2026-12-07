"""Search a complete mixed study library and open verified records on the native table that was found."""

import argparse
from contextlib import ExitStack, closing, contextmanager
from functools import lru_cache

import numpy as np

from demo.library_transfer.mixed_operations import calculate, controller, editions
from demo.library_transfer.mixed_operations.reader import CACHE, INITIAL, Ranker, sources, view
from demo.library_transfer.reader.dense import DenseEncoder
from demo.library_transfer.sql_scalar_semantics.adapter import NativeTable
from demo.library_transfer.sql_table_transfer import prepare
from fli_demo.section_mcp import Server, serve

from . import adapter

STR = {"type": "string"}
INT = {"type": "integer"}
OBJ = {"type": "object"}
PREDICATE = {
    "type": "object",
    "properties": {
        "column": INT,
        "operator": {
            "type": "string",
            "enum": ["eq", "neq", "lt", "lte", "gt", "gte", "isNull", "notNull", "contains"],
        },
        "value": {"type": ["string", "number", "null"]},
    },
    "required": ["column", "operator"],
    "additionalProperties": False,
}
SORT = {
    "type": "object",
    "properties": {"column": INT, "descending": {"type": "boolean"}},
    "required": ["column"],
    "additionalProperties": False,
}
PLAN = {
    "type": "object",
    "properties": {
        "select": {"type": "array", "items": INT, "minItems": 1},
        "distinct": {"type": "boolean"},
        "filters": {"type": "array", "items": PREDICATE},
        "anyFilters": {"type": "array", "items": PREDICATE},
        "order": {"type": "array", "items": SORT},
        "limit": INT,
    },
    "required": ["select"],
    "additionalProperties": False,
}


class LibraryServer(Server):
    def __init__(self, panel, documents, ranker, encoder):
        self.initialized = self.ready = False
        self.panel = panel
        self.docs = {d["id"]: d for d in documents}
        self.ranker, self.encoder = ranker, encoder
        self.lookup = lru_cache(maxsize=8)(self._search)
        self.verified_tables = set()
        self.tools = {
            "search_library": (
                "Find passages and source-specific reading operations in this library.",
                {"query": STR},
                ["query"],
            ),
            "read_hit": (
                "Open nearby text or the entire source at an offered hit in a search. "
                "Use the original query, numbered hit, source and revision.",
                {"query": STR, "hit": INT, "action": STR, "source": STR, "revision": STR},
                ["query", "hit", "action", "source", "revision"],
            ),
            "list_editions": (
                "List editions of the source's verified series.",
                {"source": STR, "revision": STR},
                ["source", "revision"],
            ),
            "calculate": (
                "Apply an advertised scalar expression to the entire table and verify it against the original.",
                {"source": STR, "revision": STR, "expression": OBJ},
                ["source", "revision", "expression"],
            ),
        }
        if any("table" in d and calculate.native_source(d["table"]) == "sqlite" for d in documents):
            self.tools.update(
                {
                    "select_rows": (
                        "Return named fields from matching original SQLite records. Fields are zero-based; "
                        "filters are AND with one optional anyFilters OR group. Each predicate uses column, "
                        "operator and value. Contains is case-sensitive and literal. Sort with {column,descending}. "
                        "Distinct and limit are optional. Complete answer requires the selection to fit.",
                        {"source": STR, "revision": STR, "plan": PLAN},
                        ["source", "revision", "plan"],
                    ),
                    "open_selection": (
                        "Recheck a selection against its original table and open a page of supporting rows.",
                        {"receipt": OBJ, "offset": INT, "limit": INT},
                        ["receipt"],
                    ),
                }
            )

    def _search(self, query):
        if not isinstance(query, str) or not query.strip() or len(query) > 4096:
            raise ValueError("Expected a nonempty question of at most 4,096 characters")
        vec = self.encoder.encode([query], cache=False)[0]
        scores = self.ranker.scores(query, vec)
        order = np.argsort(-scores, kind="stable")
        initial = self.ranker.pack(scores, order, INITIAL)
        return dict(initial=view(initial), offers=self.ranker.options(initial, order))

    def opening(self, pack):
        options = controller.menu(pack, self.docs, True)
        hits = []
        for offer, option in zip(pack["offers"], options, strict=True):
            doc = self.docs[offer["id"]]
            table = doc.get("table")
            hit = dict(**option, source=doc["id"], revision=doc["revision"], anchor=offer["anchor"])
            if table:
                hit["columns"] = hit["calculator"].pop("columns")
                hit["calculator"].pop("rows")
            if table and calculate.native_source(table) == "sqlite":
                hit["actions"] = [*hit["actions"], "select_rows"]
                hit["rowSelection"] = dict(
                    maxReturnedRows=32,
                    supports=["projection", "distinct", "filters", "order", "limit"],
                )
            hits.append(hit)
        return {**self.evidence(pack["initial"]), "hits": hits}

    def evidence(self, packet):
        cites = []
        for i, group in enumerate(packet["blocks"], 1):
            indices = {row[0] for row in group}
            if len(indices) != 1:
                raise ValueError("A citation unexpectedly spans multiple original sources")
            doc = self.ranker.docs[indices.pop()]
            cites.append(
                dict(
                    citation=f"[S{i}]",
                    source=doc["id"],
                    revision=doc["revision"],
                    startEndChars=[[a, b] for _, a, b in group],
                )
            )
        return dict(evidence=packet["text"], evidenceTokens=packet["tokens"], sha256=packet["sha"], sources=cites)

    def source(self, args):
        doc = self.docs.get(args["source"]) if isinstance(args["source"], str) else None
        if not doc or args["revision"] != doc["revision"]:
            raise ValueError("Source or revision is outside this library")
        return doc

    def selected(self, doc, plan, prior=None, offset=0, limit=12):
        table = doc.get("table")
        if not table or calculate.native_source(table) != "sqlite":
            raise ValueError("This source has no native row-selection action")
        # Verify source identity, original bytes, physical row ids and the exact indexed projection.
        # Reuse the frozen mixed-reader verification path before binding the selector to the same original.
        key = (doc["id"], doc["revision"])
        if key not in self.verified_tables:
            calculate.sql_calculate(table, {"op": "countRows"})
            self.verified_tables.add(key)
        origin = table["origin"]
        path = prepare.CACHE / "spider-sql-transfer" / origin["member"]
        with closing(NativeTable.open(path, origin["table"], doc["revision"])) as source:
            actual = adapter.execute(source.db, source.table, plan)
            if not actual["supported"]:
                if prior:
                    raise ValueError("Previously cited original selection no longer verifies")
                return {"status": "unavailable", "reason": actual["reason"]}
            proof = actual["receipt"]
            handle = dict(source=doc["id"], revision=doc["revision"], plan=plan, id=proof["sha256"])
            if prior is not None:
                if prior != handle:
                    raise ValueError("Selection differs from the original cited result")
                page = adapter.reopen(source.db, source.table, proof, offset=offset, limit=limit)
                if not page["supported"]:
                    raise ValueError(page["reason"])
                return dict(original=doc["title"], selection=handle, proof=page)
            return dict(
                original=doc["title"],
                columns=[source.columns[i] for i in plan["select"]],
                values=actual["value"],
                matched=proof["matched"],
                candidates=proof["candidates"],
                ordering=proof["ordering"],
                citation=handle,
            )

    def call(self, name, args):
        if name not in self.tools:
            raise ValueError("Unknown library operation")
        _, fields, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - fields.keys() or not set(required).issubset(args):
            raise ValueError("Invalid tool arguments")
        if name in {"search_library", "read_hit"}:
            if not isinstance(args["query"], str):
                raise ValueError("Expected a text query")
            pack = self.lookup(args["query"])
            if name == "search_library":
                return self.opening(pack)
            n, act = args["hit"], args["action"]
            if type(n) is not int or not 1 <= n <= len(pack["offers"]) or act not in ("nearby", "whole"):
                raise ValueError("Unknown hit or reading operation")
            option = pack["offers"][n - 1]
            if self.source(args)["id"] != option["id"]:
                raise ValueError("Search hit differs from the selected original revision")
            opened = option[act]
            if opened is None:
                raise ValueError("The complete source exceeds the reading allowance")
            return self.evidence(opened)
        if name == "open_selection":
            prior = args["receipt"]
            if not isinstance(prior, dict) or set(prior) != {"source", "revision", "plan", "id"}:
                raise ValueError("Expected a source-bound selection receipt")
            return self.selected(self.source(prior), prior["plan"], prior, args.get("offset", 0), args.get("limit", 12))
        doc = self.source(args)
        if name == "select_rows":
            return self.selected(doc, args["plan"])
        if name == "list_editions":
            text, receipt = editions.execute(self.panel, doc["id"])
            return dict(evidence=text, revision=doc["revision"], receipt=receipt["receiptSHA256"])
        if "table" not in doc:
            raise ValueError("This source has no table")
        text, proof = calculate.execute(doc["table"], args["expression"])
        return dict(supported=proof["ok"], evidence=text, receipt=proof.get("id"))


@contextmanager
def opened(panel):
    with ExitStack() as cleanup:
        docs = sources(panel)
        encoder = cleanup.enter_context(DenseEncoder(CACHE))
        ranker = Ranker(docs, 425, encoder)
        cleanup.callback(ranker.db.close)
        server = LibraryServer(panel, docs, ranker, encoder)
        cleanup.callback(server.lookup.cache_clear)
        yield server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=("A", "B"), default="B")
    args = parser.parse_args()
    with opened(args.panel) as server:
        serve(server)
