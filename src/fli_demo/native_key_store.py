"""Local point-read projection of published Office identifier tables, using active workbook generations."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from fli.generation import is_visible
from fli.ids import original_blob_path

from .context_projection import Projection, changed, identifier
from .context_projection_records import packed, sha
from .native_key_records import FORMAT, POSTING_PAGE, bounded, cells, key_id, page_id, post_id
from .table_lookup import PAGE_ROWS, normal

SCHEMA = """
CREATE TABLE IF NOT EXISTS exact_catalog(id INTEGER PRIMARY KEY CHECK(id=1), data BLOB NOT NULL);
INSERT OR IGNORE INTO exact_catalog VALUES(1,'{}');
CREATE TABLE IF NOT EXISTS exact_document(id TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS exact_item(
 doc TEXT NOT NULL, generation INTEGER NOT NULL, id TEXT NOT NULL, digest TEXT NOT NULL, data BLOB NOT NULL,
 PRIMARY KEY(doc,generation,id)
) WITHOUT ROWID;
"""


def col(n):
    result = ""
    while n:
        n, r = divmod(n - 1, 26)
        result = chr(65 + r) + result
    return result


def coords(row, first, last):
    return f"{col(first)}{row}:{col(last)}{row}"


def table_ref(doc, gen, sheet):
    return f"{doc}:{gen}:sheet:{sheet}"


def routed(meta, field, year):
    ys = meta.get(field, [])
    return bool(ys) and (year is None or year in ys or 0 in ys)


class KeyStore:
    def __init__(self, root: Path, library: str):
        self.store = Projection(Path(root) / "native-exact", library)
        self.library = library
        self.db = self.store.db
        self.last_reads = Counter()

    @classmethod
    def create(cls, root, library, *, kind="shared", bound_agent=None):
        store = Projection.create(Path(root) / "native-exact", library, kind=kind, bound_agent=bound_agent)
        try:
            store.db.executescript(SCHEMA)
        finally:
            store.close()
        return cls(root, library)

    def close(self):
        self.store.close()

    def _catalog(self):
        self.last_reads["routingCatalog"] += 1
        return json.loads(self.db.execute("SELECT data FROM exact_catalog WHERE id=1").fetchone()[0])

    def _head(self, doc):
        self.last_reads["documentPointer"] += 1
        row = self.db.execute("SELECT data FROM exact_document WHERE id=?", (doc,)).fetchone()
        return json.loads(row[0]) if row else None

    def _record(self, doc, gen, loc, *, optional=False):
        kind = (
            "key"
            if loc.startswith("k:") and loc.count(":") == 1
            else "postingsPage"
            if loc.startswith("k:")
            else "sourcePage"
        )
        self.last_reads[kind] += 1
        rec = self.db.execute(
            "SELECT digest,data FROM exact_item WHERE doc=? AND generation=? AND id=?", (doc, gen, loc)
        ).fetchone()
        if not rec and optional:
            return None
        if not rec or sha(rec["data"]) != rec["digest"]:
            raise ValueError("Missing or corrupt native exact item")
        obj = json.loads(rec["data"])
        if (obj["libraryId"], obj["documentId"], obj["generation"], obj["id"]) != (
            self.library,
            doc,
            gen,
            f"{doc}:{gen}:{loc}",
        ):
            raise ValueError("Native record does not belong to the requested source generation")
        return obj["payload"]

    def _put_pointer(self, doc, head, catalog):
        self.db.execute(
            "INSERT INTO exact_document VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (doc, bounded(head)),
        )
        self.db.execute("UPDATE exact_catalog SET data=? WHERE id=1", (bounded(catalog),))
        self.store._advance()

    def prepare(self, plan):
        return plan

    def pointer_records(self, doc, gen, plan):
        head = {
            "id": doc,
            "libraryId": self.library,
            "documentId": doc,
            "generation": gen,
            "activeGeneration": gen,
            "status": "ready",
            "source": plan.source,
            "sourceSHA256": plan.original_sha,
            "identity": plan.identity,
            "sheets": plan.sheets,
            "sampled": plan.sample,
            "originalBlobPath": original_blob_path(self.library, doc, gen, plan.source),
        }
        route = {
            "generation": gen,
            "fields": plan.routing,
            "partialTables": {
                table_ref(doc, gen, i): t["partialFields"] for i, t in enumerate(plan.sheets) if t["partialFields"]
            },
        }
        bounded(head)
        return head, route

    def item(self, doc, gen, loc, payload):
        obj = {
            "id": f"{doc}:{gen}:{loc}",
            "libraryId": self.library,
            "documentId": doc,
            "generation": gen,
            "kind": FORMAT,
            "payload": payload,
        }
        raw = bounded(obj)
        return doc, gen, loc, sha(raw), raw

    def publish(self, doc, plan, *, expected_generation=None):
        identifier(doc)
        plan = self.prepare(plan)
        with self.store.snapshot(write=True):
            previous = self._head(doc)
            self.store._check_expected(previous, expected_generation)
            if (
                previous
                and is_visible({"generation": previous["generation"]}, previous)
                and previous["identity"] == plan.identity
            ):
                return {"changed": False, "generation": previous["generation"]}
            gen = (previous["generation"] if previous else 0) + 1
            head, route = self.pointer_records(doc, gen, plan)
            catalog = self._catalog()
            catalog[doc] = route
            bounded(catalog)
            items = (self.item(doc, gen, loc, payload) for loc, payload in plan.records.items())
            self.db.executemany("INSERT INTO exact_item VALUES(?,?,?,?,?)", items)
            self._put_pointer(doc, head, catalog)
            self.db.execute("DELETE FROM exact_item WHERE doc=? AND generation<>?", (doc, gen))
            return {"changed": True, "generation": gen, "immutableItems": len(plan.records)}

    def retire(self, doc, *, expected_generation=None):
        identifier(doc)
        with self.store.snapshot(write=True):
            head = self._head(doc)
            self.store._check_expected(head, expected_generation)
            if not head or (head["activeGeneration"] is None and head.get("pendingGeneration") is None):
                return False
            catalog = self._catalog()
            catalog.pop(doc, None)
            self._put_pointer(
                doc,
                {
                    "id": doc,
                    "documentId": doc,
                    "libraryId": self.library,
                    "generation": head["generation"] + 1,
                    "status": "deleting",
                    "activeGeneration": None,
                },
                catalog,
            )
            self.db.execute("DELETE FROM exact_item WHERE doc=?", (doc,))
            return True

    def _active(self, doc, gen):
        head = self._head(doc)
        if not is_visible({"generation": gen}, head):
            raise changed()
        return head

    def _row(self, head, sheet_number, line, page, cache):
        doc, gen = head["documentId"], head["activeGeneration"]
        key = doc, gen, sheet_number, page
        if key not in cache:
            cache[key] = {n: (xl, t) for n, xl, t in self._record(doc, gen, page_id(sheet_number, page))}
        if line not in cache[key]:
            raise ValueError("A native posting did not resolve to the referenced source line")
        return cache[key][line]

    def _locations(self, field, value, year, table, catalog):
        result = []
        unknown = 0
        known_fields = {k for summary in catalog.values() for k in summary["fields"]}
        if field not in known_fields:
            raise ValueError("Unknown indexed identifier field")
        known_table = False
        candidates = catalog
        if table is not None:
            if not isinstance(table, str) or len(table.rsplit(":", 3)) != 4:
                raise ValueError("Unknown or stale table reference")
            doc = table.rsplit(":", 3)[0]
            candidates = {doc: catalog[doc]} if doc in catalog else {}
        for doc, summary in sorted(candidates.items()):
            if not routed(summary["fields"], field, year) and table is None:
                continue
            gen = summary["generation"]
            head = self._active(doc, gen)
            for n, sheet in enumerate(head["sheets"]):
                ref = table_ref(doc, gen, n)
                if table is not None and table != ref:
                    continue
                known_table = True
                if not routed(sheet["routing"], field, year):
                    continue
                key = key_id(field, value, n)
                item = self._record(doc, gen, key, optional=True)
                if not item:
                    continue
                if (item["field"], item["value"]) != (field, value):
                    raise ValueError("Mismatched exact key identity")
                if year is not None:
                    unknown += item["scopes"].get("0", 0)
                count = item["total"] if year is None else item["scopes"].get(str(year), 0)
                if count:
                    result.append((head, n, key, item, count))
        if table is not None and not known_table:
            raise ValueError("Unknown or stale table reference")
        return result, unknown

    def _window(self, location, year, start, end):
        head, _, key, item, _ = location
        if "rows" in item:
            return [h for h in item["rows"] if year is None or h[3] == year][start:end]
        rows = []
        scope = "all" if year is None or len(item["scopes"]) == 1 else year
        for page in range(start // POSTING_PAGE, (end - 1) // POSTING_PAGE + 1):
            postings = self._record(head["documentId"], head["activeGeneration"], post_id(key, scope, page))
            first = page * POSTING_PAGE
            rows.extend(postings[max(start - first, 0) : end - first])
        if len(rows) != end - start:
            raise ValueError("Inconsistent exact posting page count")
        return rows

    def lookup(
        self, field, value, *, fiscal_year=None, table=None, offset=0, limit=PAGE_ROWS, expected_result=None, agent=None
    ):
        if not all(isinstance(v, str) and v.strip() for v in (field, value)) or len(value) > 100 or len(field) > 120:
            raise ValueError("Expected bounded literal field and value")
        if (
            type(offset) is not int
            or offset < 0
            or type(limit) is not int
            or not 1 <= limit <= PAGE_ROWS
            or (fiscal_year is not None and (type(fiscal_year) is not int or not 1000 <= fiscal_year <= 9999))
        ):
            raise ValueError("Invalid lookup bounds")
        self.last_reads = Counter(library=1)
        with self.store.snapshot(agent=agent) as lib:
            catalog = self._catalog()
            f, v = normal(field), normal(value)
            locations, unknown = self._locations(f, v, fiscal_year, table, catalog)
            total = sum(x[-1] for x in locations)
            rid = sha(packed([self.library, lib["revision"], f, v, fiscal_year, table, total, unknown]).encode())
            if (offset or expected_result is not None) and expected_result != rid:
                raise changed()
            if offset > total:
                raise ValueError("Offset exceeds matching rows")
            seen = 0
            entries = []
            sources = {}
            bound = []
            cache = {}
            sampled = any(
                f in fields
                for info in catalog.values()
                for ref, fields in info.get(
                    "partialTables", {"*": info["fields"]} if info.get("sampled") else {}
                ).items()
                if table is None or ref in ("*", table)
            )
            for location in locations:
                head, idx, _, _, count = location
                start = max(0, offset - seen)
                end = min(count, offset + limit - seen)
                seen += count
                if end <= start:
                    continue
                sheet = head["sheets"][idx]
                doc = head["documentId"]
                gen = head["activeGeneration"]
                ref = table_ref(doc, gen, idx)
                for sheet_id, line, page, year in self._window(location, fiscal_year, start, end):
                    if idx != sheet_id or (fiscal_year is not None and fiscal_year != year):
                        raise ValueError("Native posting scope mismatch")
                    native, text = self._row(head, idx, line, page, cache)
                    row = cells(text)
                    labels = sheet["labels"]
                    left = sheet["firstColumn"]
                    if len(row) != len(labels) or not any(
                        normal(h) == f and normal(c) == v for h, c in zip(labels, row, strict=True)
                    ):
                        raise ValueError("Source cells do not contain the posted exact key")
                    base = {
                        "libraryId": self.library,
                        "documentId": doc,
                        "generation": gen,
                        "sourceSHA256": head["sourceSHA256"],
                        "snapshotSHA256": sheet["snapshotSHA256"],
                        "sheetIndex": idx,
                    }
                    loc = {"sourceFile": head["source"], "sheet": sheet["sheet"], **base}
                    for n, xl, first, last, role, raw in [
                        *sheet["preamble"],
                        [line, native, left, left + len(row) - 1, "data", text],
                    ]:
                        cite = f"{sheet['snapshot']}:L{n}-L{n}"
                        sources[doc, idx, n] = {
                            "document": sheet["snapshot"],
                            "start_line": n,
                            "end_line": n,
                            "source_sha256": sheet["snapshotSHA256"],
                            "citation": cite,
                            "text": raw,
                            "nativeLocation": {**loc, "range": coords(xl, first, last), "role": role},
                        }
                    cite = f"{sheet['snapshot']}:L{line}-L{line}"
                    header = sheet["headerLine"]
                    head_cite = f"{sheet['snapshot']}:L{header}-L{header}"
                    entries.append(
                        {
                            "rowCitation": cite,
                            "columnsCitation": head_cite,
                            "tableReference": ref,
                            "handle": {**base, "line": line, "page": page},
                        }
                    )
                    bound.append(
                        {
                            "rowCitation": cite,
                            "columnsCitation": head_cite,
                            "cells": [
                                {"column": i, "label": h, "value": c}
                                for i, (h, c) in enumerate(zip(labels, row, strict=True), 1)
                            ],
                        }
                    )
            nxt = offset + len(entries)
            if len(entries) != min(limit, total - offset):
                raise ValueError("Incomplete native exact page")
            return {
                "kind": "source_passages",
                "sources": [sources[k] for k in sorted(sources)],
                "boundCells": bound,
                "match": {
                    "field": field,
                    "value": value,
                    "fiscalYear": fiscal_year,
                    "tableReference": table,
                    "matchedRows": total,
                    "matchesWithoutVerifiedFiscalYear": unknown,
                    "resultId": rid,
                    "offset": offset,
                    "nextOffset": nxt if nxt < total else None,
                    "complete": not offset and nxt == total and not unknown and not sampled,
                    "scope": "Published native identifier columns",
                    "includesSampledSnapshot": sampled,
                    "rows": entries,
                },
            }

    def resolve(self, handle, *, agent=None):
        with self.store.snapshot(agent=agent):
            if handle.get("libraryId") != self.library or any(
                type(handle.get(k)) is not int or handle[k] < 0 for k in ("generation", "sheetIndex", "line", "page")
            ):
                raise changed()
            head = self._active(identifier(handle["documentId"]), handle["generation"])
            idx = handle["sheetIndex"]
            if idx >= len(head["sheets"]) or head["sourceSHA256"] != handle.get("sourceSHA256"):
                raise changed()
            sheet = head["sheets"][idx]
            if sheet["snapshotSHA256"] != handle.get("snapshotSHA256"):
                raise changed()
            native, text = self._row(head, idx, handle["line"], handle["page"], {})
            return {"text": text, "sheet": sheet["sheet"], "nativeRow": native, "sourceSHA256": head["sourceSHA256"]}
