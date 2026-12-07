"""Publish immutable native exact records in bounded batches before moving the active-document pointer."""

from __future__ import annotations

import hashlib
from copy import deepcopy
from dataclasses import dataclass, replace

from fli.generation import is_obsolete

from .context_projection import changed, identifier
from .context_projection_records import packed, sha
from .native_key_records import bounded

SCHEMA = """
CREATE TABLE IF NOT EXISTS exact_stage_progress(
 doc TEXT NOT NULL,generation INTEGER NOT NULL,seal TEXT NOT NULL,cursor INTEGER NOT NULL,certified INTEGER NOT NULL,
 PRIMARY KEY(doc,generation)
) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class Ticket:
    document: str
    generation: int
    seal: str
    already_active: bool = False


class StagedPublication:
    """A process can rebuild this object from the same original import and resume by its exact plan seal."""

    def __init__(self, store, document, plan):
        self.store = store
        self.doc = identifier(document)
        selected = store.prepare(plan)
        self.plan = replace(selected, sheets=deepcopy(selected.sheets), routing=deepcopy(selected.routing))
        self.ids = tuple(sorted(selected.records))
        self.content = {k: sha(bounded(selected.records[k])) for k in self.ids}
        self.control = self._control()
        h = hashlib.sha256(self.control)
        for loc in self.ids:
            h.update(packed([loc, self.content[loc]]).encode())
        self.seal = h.hexdigest()
        self.store.db.executescript(SCHEMA)

    def _control(self):
        return packed(
            [
                self.store.library,
                self.doc,
                self.plan.identity,
                self.plan.source,
                self.plan.original_sha,
                self.plan.sheets,
                self.plan.routing,
                self.plan.sample,
            ]
        ).encode()

    def _set_document(self, doc):
        self.store.db.execute(
            "INSERT INTO exact_document VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (self.doc, bounded(doc)),
        )

    def reserve(self, *, expected_generation=None, supersede=False):
        if expected_generation is not None and (type(expected_generation) is not int or expected_generation < 0):
            raise ValueError("Expected a nonnegative generation")
        with self.store.store.snapshot(write=True):
            previous = self.store._head(self.doc)
            newest = previous["generation"] if previous else 0
            if previous and previous.get("pendingSeal") == self.seal:
                if expected_generation not in (None, newest, previous["baseGeneration"]):
                    raise changed()
                return Ticket(self.doc, newest, self.seal)
            if previous and previous.get("activePlanSeal") == self.seal and not previous.get("pendingGeneration"):
                if expected_generation not in (None, newest, previous.get("baseGeneration")):
                    raise changed()
                return Ticket(self.doc, newest, self.seal, True)
            self.store.store._check_expected(previous, expected_generation)
            if previous and previous.get("pendingGeneration") and not (supersede and expected_generation == newest):
                raise changed()
            generation = newest + 1
            head = dict(
                previous
                or {"id": self.doc, "libraryId": self.store.library, "documentId": self.doc, "activeGeneration": None}
            )
            head.update(
                generation=generation,
                status="processing",
                pendingGeneration=generation,
                pendingSeal=self.seal,
                baseGeneration=newest,
            )
            self._set_document(head)
            return Ticket(self.doc, generation, self.seal)

    def _current(self, ticket):
        if (ticket.document, ticket.seal) != (self.doc, self.seal):
            raise changed()
        head = self.store._head(self.doc)
        if not head or (head.get("pendingGeneration"), head.get("pendingSeal")) != (ticket.generation, self.seal):
            raise changed()
        return head

    def _progress(self, ticket):
        found = self.store.db.execute(
            "SELECT seal,cursor,certified FROM exact_stage_progress WHERE doc=? AND generation=?",
            (self.doc, ticket.generation),
        ).fetchone()
        if found and found["seal"] != self.seal:
            raise changed()
        return (found["cursor"], bool(found["certified"])) if found else (0, False)

    def _item(self, gen, loc):
        value = self.plan.records[loc]
        if sha(bounded(value)) != self.content[loc]:
            raise ValueError("Native source record changed after the publish plan was frozen")
        return self.store.item(self.doc, gen, loc, value)

    def batch(self, ticket, *, limit=80, byte_limit=512 * 1024, offset=None):
        if type(limit) is not int or not 1 <= limit <= 90 or not 1 <= byte_limit <= 1024 * 1024:
            raise ValueError("Invalid native staged write budget")
        if offset is not None and (type(offset) is not int or offset < 0):
            raise ValueError("Invalid staged write offset")
        with self.store.store.snapshot(write=True):
            self._current(ticket)
            start, _ = self._progress(ticket)
            if offset is not None and offset > start:
                raise ValueError("A staged write cannot skip preceding records")
            if offset is not None and offset < start:
                return {"next": start, "created": 0, "replayed": True}
            stop = start
            size = created = 0
            for loc in self.ids[start : start + limit]:
                item = self._item(ticket.generation, loc)
                if size + len(item[-1]) > byte_limit:
                    if stop == start:
                        raise ValueError("A native exact record exceeds this batch's byte budget")
                    break
                inserted = self.store.db.execute("INSERT OR IGNORE INTO exact_item VALUES(?,?,?,?,?)", item)
                if not inserted.rowcount:
                    row = self.store.db.execute(
                        "SELECT digest,data FROM exact_item WHERE doc=? AND generation=? AND id=?", item[:3]
                    ).fetchone()
                    if (row["digest"], row["data"]) != item[3:]:
                        raise ValueError("A create-only native item has conflicting bytes")
                created += inserted.rowcount
                stop += 1
                size += len(item[-1])
            self.store.db.execute(
                "INSERT INTO exact_stage_progress VALUES(?,?,?,?,0) ON CONFLICT(doc,generation) "
                "DO UPDATE SET cursor=excluded.cursor",
                (self.doc, ticket.generation, self.seal, stop),
            )
            return {"next": stop, "created": created, "payloadBytes": size, "replayed": False}

    def certify(self, ticket):
        # Certification touches the immutable artifact partition. Publishing its pointer is a separate transaction.
        with self.store.store.snapshot(write=True):
            self._current(ticket)
            cursor, certified = self._progress(ticket)
            if cursor != len(self.ids):
                raise ValueError("Native generation still has unstaged records")
            if certified:
                return
            db_rows = self.store.db.execute(
                "SELECT id,digest,data FROM exact_item WHERE doc=? AND generation=? ORDER BY id",
                (self.doc, ticket.generation),
            )
            for loc, row in zip(self.ids, db_rows, strict=True):
                expected = self._item(ticket.generation, loc)
                if (row["id"], row["digest"], row["data"]) != (loc, expected[-2], expected[-1]):
                    raise ValueError("Staged native evidence differs from the frozen publish plan")
            self.store.db.execute(
                "INSERT INTO exact_stage_progress VALUES(?,?,?,?,1) ON CONFLICT(doc,generation) "
                "DO UPDATE SET certified=1",
                (self.doc, ticket.generation, self.seal, cursor),
            )

    def activate(self, ticket):
        with self.store.store.snapshot(write=True):
            current = self._current(ticket)
            if self._control() != self.control:
                raise ValueError("Native control metadata changed after the publish plan was frozen")
            cursor, certified = self._progress(ticket)
            if cursor != len(self.ids) or not certified:
                raise ValueError("Native generation requires a verified complete seal")
            head, route = self.store.pointer_records(self.doc, ticket.generation, self.plan)
            head.update(activePlanSeal=self.seal, baseGeneration=current["baseGeneration"])
            catalog = self.store._catalog()
            catalog[self.doc] = route
            self.store._put_pointer(self.doc, head, catalog)

    def collect(self):
        with self.store.store.snapshot(write=True):
            meta = self.store._head(self.doc)
            if not meta:
                return 0
            generations = {
                x[0]
                for x in self.store.db.execute(
                    "SELECT generation FROM exact_stage_progress WHERE doc=? UNION SELECT DISTINCT generation FROM "
                    "exact_item WHERE doc=?",
                    (self.doc, self.doc),
                )
            }
            count = 0
            for gen in generations:
                if is_obsolete(gen, meta):
                    count += self.store.db.execute(
                        "DELETE FROM exact_item WHERE doc=? AND generation=?", (self.doc, gen)
                    ).rowcount
                    self.store.db.execute(
                        "DELETE FROM exact_stage_progress WHERE doc=? AND generation=?", (self.doc, gen)
                    )
            return count

    def run(self, *, expected_generation=None, supersede=False, batches=None, limit=80):
        if batches is not None and (type(batches) is not int or batches < 1):
            raise ValueError("Expected a positive staged batch limit")
        ticket = self.reserve(expected_generation=expected_generation, supersede=supersede)
        summary = {"generation": ticket.generation, "planSHA256": self.seal, "plannedItems": len(self.ids)}
        if ticket.already_active:
            return {**summary, "state": "already_published"}
        n = 0
        while batches is None or n < batches:
            result = self.batch(ticket, limit=limit)
            n += 1
            if result["next"] == len(self.ids):
                self.certify(ticket)
                self.activate(ticket)
                return {**summary, "state": "published", "batchCalls": n, "purgedRetiredItems": self.collect()}
        return {**summary, "state": "pending", "batchCalls": n, "nextItem": result["next"]}
