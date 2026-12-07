"""Persist exact worksheet rows with inline cell headers or one immutable shared worksheet header."""

from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
from collections import Counter, OrderedDict, defaultdict
from contextlib import contextmanager
from pathlib import Path

from openpyxl.utils import get_column_letter

from .context_projection import identifier
from .context_projection_records import packed, sha
from .native_key_records import bounded
from .table_lookup import normal
from .worksheet_grid import project
from .worksheet_grid_mcp import ENTRY, words

FORMAT = "fli.worksheet.evidence.v1"
MODES = ("inline", "shared")
CACHE_LIMIT = 8
DDL = """CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY CHECK(id=1), layout TEXT, library TEXT, format TEXT);
CREATE TABLE IF NOT EXISTS item (pk TEXT, id TEXT, digest TEXT NOT NULL, body BLOB NOT NULL,
PRIMARY KEY (pk,id)) WITHOUT ROWID;"""


def hashed(value):
    return sha(packed(value).encode())


def key_text(label):
    if not isinstance(label, str) or not label.strip():
        raise ValueError("An original worksheet label is required")
    return " ".join(words(label)) or normal(label)


def item_id(revision, label):
    return f"rows:{revision}:{hashed(label)}"


def printed(line):
    values = {coord: json.loads(quote) for coord, quote in ENTRY.findall(line)}
    if " | ".join(f"{c}={json.dumps(v, ensure_ascii=False)}" for c, v in values.items()) != line:
        raise ValueError("Worksheet line is not a reversible list of printed cells")
    return values


def compile_grid(workbook):
    # Bind both the native cells and the revision digest to one byte snapshot even if the caller replaces the file.
    original = workbook.read_bytes()
    with tempfile.TemporaryDirectory(prefix="fli-grid-revision-") as folder:
        pinned = Path(folder) / workbook.name
        pinned.write_bytes(original)
        projection, profile = project(pinned)
    lines = projection.splitlines()
    lo, hi = profile["headerRows"]
    anchors = {k: v for line in lines[lo - 1 : hi] for k, v in printed(line).items()}
    columns = profile["columnPaths"]
    if list(columns) != [get_column_letter(i + 1) for i in range(len(columns))]:
        raise ValueError("Expected the physical worksheet columns in order")
    if set(anchors) != {a for points in columns.values() for a in points}:
        raise ValueError("Unbound printed header in native worksheet")
    header = {
        "keyColumn": profile["keyColumn"],
        "context": [
            {"role": role, "row": n, "cells": printed(lines[n - 1])}
            for role, rows in [("title", profile["titleRows"]), ("date", profile["dateRows"])]
            for n in rows
        ],
        "columns": columns,
        "labels": anchors,
    }
    source = {
        "workbook": profile["workbook"],
        "workbookSHA256": profile["workbookSHA256"],
        "worksheet": profile["worksheet"],
        "snapshot": profile["workbook"] + ".md",
        "sourceSHA256": profile["sourceSHA256"],
    }
    if sha(original) != source["workbookSHA256"] or sha(projection.encode()) != source["sourceSHA256"]:
        raise ValueError("Workbook or projected source changed while binding worksheet")
    revision = hashed([FORMAT, source, header])
    groups = defaultdict(list)
    for raw, label in profile["rowLabels"].items():
        n = int(raw)
        found = printed(lines[n - 1])
        points = [f"{col}{n}" for col in columns]
        if set(found) - set(points) or found.get(f"{header['keyColumn']}{n}") != label:
            raise ValueError("Worksheet row label or shape differs from the native source")
        groups[key_text(label)].append([n, [found.get(a) for a in points]])
    return source, revision, header, groups


class WorksheetStore:
    def __init__(self, path, *, header_cache=True):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        try:
            row = self.db.execute("SELECT layout,library,format FROM config WHERE id=1").fetchone()
            if not row or row[0] not in MODES or row[2] != FORMAT:
                raise ValueError("Unsupported worksheet store")
            self.mode, self.library, _ = row
        except BaseException:
            self.db.close()
            raise
        self.cache = OrderedDict() if header_cache else None
        self.last_reads = Counter()
        self.last_bytes = 0

    @classmethod
    def create(cls, path, layout, library="census"):
        if layout not in MODES:
            raise ValueError("Unknown worksheet storage layout")
        identifier(library)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        try:
            db.executescript(DDL)
            with db:
                db.execute("INSERT OR IGNORE INTO config VALUES(1,?,?,?)", (layout, library, FORMAT))
                if db.execute("SELECT layout,library,format FROM config WHERE id=1").fetchone() != (
                    layout,
                    library,
                    FORMAT,
                ):
                    raise ValueError("Database belongs to a different library, format or layout")
        finally:
            db.close()
        return cls(path)

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self, write=False):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def partition(self, document):
        return hashed([self.library, identifier(document)])

    def read_item(self, pk, item, kind, *, optional=False):
        self.last_reads[kind] += 1
        record = self.db.execute("SELECT body,digest FROM item WHERE pk=? AND id=?", (pk, item)).fetchone()
        if not record and optional:
            return None
        if not record or sha(record[0]) != record[1]:
            raise ValueError("Missing or corrupt worksheet item")
        result = json.loads(record[0])
        self.last_bytes += len(record[0])
        if (result["pk"], result["id"], result["kind"]) != (pk, item, kind):
            raise ValueError("Wrong worksheet item identity")
        return result

    def put_item(self, pk, item, kind, payload, *, mutable=False):
        raw = bounded({"pk": pk, "id": item, "kind": kind, **payload})
        digest = sha(raw)
        if mutable:
            self.db.execute("INSERT OR REPLACE INTO item VALUES(?,?,?,?)", (pk, item, digest, raw))
        else:
            self.db.execute("INSERT OR IGNORE INTO item VALUES(?,?,?,?)", (pk, item, digest, raw))
            stored = self.db.execute("SELECT body,digest FROM item WHERE pk=? AND id=?", (pk, item)).fetchone()
            if stored != (raw, digest):
                raise ValueError("Existing immutable worksheet item differs")

    def publish(self, workbook, *, expected_revision=None):
        source, revision, header, groups = compile_grid(Path(workbook))
        pk = self.partition(source["workbook"])
        header_id = "headers:" + revision
        paths = [[[ref, header["labels"][ref]] for ref in refs] for refs in header["columns"].values()]
        with self.transaction(write=True):
            previous = self.read_item(pk, "active", "active", optional=True)
            if expected_revision is not None and (not previous or previous["revision"] != expected_revision):
                raise ValueError("Active worksheet revision changed before publication")
            if self.mode == "shared":
                self.put_item(pk, header_id, "headers", {"revision": revision, **header})
            for label, rows in groups.items():
                if self.mode == "shared":
                    content = {"headerId": header_id, "rows": rows}
                else:
                    content = {
                        "keyColumn": header["keyColumn"],
                        "context": header["context"],
                        "rows": [[n, [[v, path] for v, path in zip(vals, paths, strict=True)]] for n, vals in rows],
                    }
                self.put_item(pk, item_id(revision, label), "rows", {"revision": revision, "key": label, **content})
            self.put_item(
                pk, "active", "active", {"library": self.library, "revision": revision, "source": source}, mutable=True
            )
        return revision

    def _header(self, pk, revision, header_id):
        if header_id != "headers:" + revision:
            raise ValueError("Row references a different worksheet revision")
        cache_key = (pk, header_id)
        if self.cache is not None and cache_key in self.cache:
            self.cache.move_to_end(cache_key)
            return self.cache[cache_key]
        record = self.read_item(pk, header_id, "headers")
        if record["revision"] != revision:
            raise ValueError("Header identity differs from the row revision")
        # Prepare immutable header tuples once. Each returned packet receives independent lists/dicts.
        paths = tuple(tuple((r, record["labels"][r]) for r in refs) for refs in record["columns"].values())
        result = record["keyColumn"], packed(record["context"]), paths
        if self.cache is not None:
            self.cache[cache_key] = result
            if len(self.cache) > CACHE_LIMIT:
                self.cache.popitem(last=False)
        return result

    def get(self, document, label, *, expected_revision=None, columns=None):
        pk = self.partition(document)
        key = key_text(label)
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction():
            head = self.read_item(pk, "active", "active", optional=True)
            if not head:
                raise KeyError(document)
            if head["library"] != self.library or head["source"]["workbook"] != document:
                raise ValueError("Worksheet active pointer belongs to a different source")
            revision = head["revision"]
            if expected_revision is not None and expected_revision != revision:
                raise ValueError("Requested worksheet revision is no longer active")
            out = {"revision": revision, "source": head["source"], "context": [], "matches": []}
            group = self.read_item(pk, item_id(revision, key), "rows", optional=True)
            if group is None:
                return out
            if (group["key"], group["revision"]) != (key, revision):
                raise ValueError("Original row key or revision mismatch")
            if self.mode == "shared":
                key_col, context, paths = self._header(pk, revision, group["headerId"])
                out["context"] = json.loads(context)
            else:
                key_col = group["keyColumn"]
                out["context"] = group["context"]
            selected = set(columns or ())
            for n, row in group["rows"]:
                bound = zip(row, paths, strict=True) if self.mode == "shared" else row
                values = {}
                cellkey = None
                for i, (v, trail) in enumerate(bound, 1):
                    col = get_column_letter(i)
                    address = col + str(n)
                    if col == key_col:
                        cellkey = {"address": address, "value": v}
                    if not selected or col in selected:
                        values[col] = {
                            "address": address,
                            "value": v,
                            "headerPath": [{"range": r, "text": t} for r, t in trail],
                        }
                if selected - set(values):
                    raise ValueError("A requested column does not exist in this worksheet")
                if cellkey is None or key_text(cellkey["value"]) != key:
                    raise ValueError("Stored worksheet label mismatch")
                out["matches"].append(
                    {
                        "nativeRow": n,
                        "citation": f"{head['source']['snapshot']}:L{n}-L{n}",
                        "rowLabel": cellkey,
                        "values": values,
                    }
                )
            return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("database", type=Path)
    build.add_argument("workbooks", nargs="+", type=Path)
    build.add_argument("--layout", choices=MODES, required=True)
    build.add_argument("--library", default="census")
    read = sub.add_parser("get")
    read.add_argument("database", type=Path)
    read.add_argument("document")
    read.add_argument("label")
    read.add_argument("--column", action="append")
    read.add_argument("--expected-revision")
    a = parser.parse_args()
    try:
        store = (
            WorksheetStore.create(a.database, a.layout, a.library)
            if a.command == "build"
            else WorksheetStore(a.database)
        )
        try:
            if a.command == "build":
                for p in a.workbooks:
                    print(p.name, store.publish(p))
            else:
                result = store.get(a.document, a.label, expected_revision=a.expected_revision, columns=a.column)
                print(
                    json.dumps({"evidence": result, "pointReads": dict(store.last_reads)}, ensure_ascii=False, indent=2)
                )
        finally:
            store.close()
    except (KeyError, OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
