"""A library-local, durable source context projection. SQLite simulates the storage boundary."""

from __future__ import annotations

import json
import sqlite3
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from fli.errors import ApiError, document_not_found, library_not_found
from fli.generation import is_visible
from fli.ids import original_blob_path, safe_file_name
from fli.permissions import check_search_allowed

from .context_projection_records import FORMAT, Prepared, lookup_terms, packed, sha
from .section_discovery import HITS, QUERY_CHARS, READ_CHARS, Library, Section, SourceDocument
from .section_links_mcp import codes
from .source_context import Line, Rule, SourceContext, source_groups, table_cells, words

SCHEMA = """
CREATE TABLE IF NOT EXISTS library (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, bound TEXT, status TEXT NOT NULL, revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS document (
 slot INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, generation INTEGER NOT NULL,
 activeGeneration INTEGER, status TEXT NOT NULL, digest TEXT, artifactDigest TEXT, body BLOB, artifact TEXT
);
CREATE INDEX IF NOT EXISTS name_binding ON document(name) WHERE activeGeneration IS NOT NULL;
CREATE TABLE IF NOT EXISTS rule_term (
 term TEXT NOT NULL, doc TEXT NOT NULL, PRIMARY KEY(term, doc)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS rule_doc ON rule_term(doc);
CREATE TABLE IF NOT EXISTS heading_term (
 term TEXT NOT NULL, doc TEXT NOT NULL, PRIMARY KEY(term, doc)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS heading_doc ON heading_term(doc);
CREATE TABLE IF NOT EXISTS passage (
 rowid INTEGER PRIMARY KEY, doc TEXT NOT NULL, node TEXT NOT NULL, lo INTEGER NOT NULL, hi INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS passage_doc ON passage(doc);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_index USING fts5(path,body,tokenize='porter unicode61');
"""
METADATA = "slot,id,name,generation,activeGeneration,status,digest,artifactDigest"


def identifier(value):
    if not isinstance(value, str) or not value or value != safe_file_name(value) or len(value.encode()) > 255:
        raise ValueError("Expected a single nonempty identifier without separators or controls")
    return value


def changed():
    return ApiError(409, "document_changed", "The source revision or its projection is no longer active")


def values(connection, sql, items):
    """Bound SQL variable count independently of query size or source length."""
    items = sorted(set(items))
    for begin in range(0, len(items), 400):
        batch = items[begin : begin + 400]
        yield from connection.execute(sql.replace("{in}", ",".join("?" for _ in batch)), batch)


@dataclass
class Layout:
    meta: dict
    sections: dict
    artifact: dict

    @cached_property
    def boundaries(self):
        # Production Markdown coordinates count decoded Unicode characters after the optional UTF-8 BOM.
        source = next(iter(self.sections.values())).document
        offsets = {0: 1}
        position = 0
        for n, line in enumerate(source.lines, 1):
            position += len(line.removeprefix("\ufeff") if n == 1 else line)
            offsets[position] = n + 1
        return offsets

    @classmethod
    def load(cls, meta, body, artifact):
        if sha(body) != meta["digest"] or sha(artifact.encode()) != meta["artifactDigest"]:
            raise ApiError(409, "integrity_failure", "Stored source or projection failed its recorded digest")
        coordinates = json.loads(artifact)
        if coordinates["format"] != FORMAT:
            raise ApiError(409, "projection_format", "The local reader does not support this projection format")
        source = SourceDocument(meta["id"], meta["digest"], tuple(body.decode("utf-8").splitlines(keepends=True)))
        sections = {}
        paths = {"n0": (meta["name"],)}
        for node, parent, title, start, end in coordinates["nodes"]:
            path = (*paths[parent], title) if parent else (title,)
            paths[node] = path
            sections[node] = Section(source, node, path, start, end)
        return cls(meta, sections, coordinates)


class BoundContext(SourceContext):
    """For durable IDs, an explicit subject link can bind only its unique active display name."""

    def __init__(self):
        super().__init__([])
        self.subject_targets = {}

    def _relation(self, rule, section, headings, body, body_codes, query_tokens):
        target = self.subject_targets.get(rule.line.key)
        if target is not None and section.document.name not in target:
            return None
        return super()._relation(rule, section, headings, body, body_codes, query_tokens)


def build_view(layouts, link_targets):
    """Hydrate compact authored coordinates into the same decision engine as the MCP reader."""
    view = BoundContext()
    for layout in layouts:
        doc = layout.meta["id"]
        ancestors = {}
        for section in layout.sections.values():
            view.sections[section.reference] = section
            path = section.path
            parent = ancestors.get(path[:-1], ())
            ancestors[path] = (*parent, Line(section, section.start)) if section.node != "n0" else ()
            view.ancestry[section.reference] = ancestors[path]
        for node, n, first, last in layout.artifact["tables"]:
            header = Line(layout.sections[node], n)
            for i in range(first, last + 1):
                view.tables[doc, i] = header
        for first, last in layout.artifact["fences"]:
            view.fenced.update((doc, i) for i in range(first, last + 1))
        for entry in layout.artifact["authority"]:
            section = layout.sections[entry["node"]]
            line = Line(section, entry["line"])
            header = Line(section, entry["header"]) if entry["header"] is not None else None
            subject = tuple(entry["subject"])
            links = frozenset(link_targets[name] for name in entry["links"] if name in link_targets)
            if entry["subjectLinks"]:
                view.subject_targets[line.key] = {link_targets[n] for n in entry["subjectLinks"] if n in link_targets}
            scope = " ".join(c for i, c in enumerate(table_cells(line.text)) if i != entry["identityColumn"])
            rule = Rule(
                line, header, subject, frozenset(entry["codes"]), links, not header, tuple(entry["bounds"]), scope
            )
            i = len(view.rules)
            view.rules.append(rule)
            for term in {*subject, *rule.labels, *links}:
                view.postings[term].add(i)
            if header:
                view.same_subject[header.key, subject].add(i)
                for key in {subject[-1], *rule.labels}:
                    view.table_rules[header.key][key].add(i)
                view.row_rule[line.key] = i
            else:
                view.per_file[doc].add(i)
            view.subject_scopes[subject].add(section.reference)
    return view


class RankedRows:
    """The existing passage ranker indexes its rows through this minimal mapping."""

    def __init__(self, store):
        self.store = store

    def __getitem__(self, row):
        doc, node, lo, hi = self.store.db.execute("SELECT doc,node,lo,hi FROM passage WHERE rowid=?", (row,)).fetchone()
        return self.store._layout(doc).sections[node], lo, hi


class Projection:
    def __init__(self, root: Path, library_id: str):
        self.library_id = identifier(library_id)
        self.path = Path(root) / f"{sha(self.library_id.encode())}.sqlite3"
        if not self.path.is_file():
            raise library_not_found(library_id)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self._layouts = OrderedDict()
        self._views = OrderedDict()
        self.passage_rows = RankedRows(self)
        self.arm = "passages"

    @classmethod
    def create(cls, root: Path, library_id: str, *, kind="shared", bound_agent=None):
        identifier(library_id)
        if kind not in {"shared", "personal"} or (kind == "personal") != bool(bound_agent):
            raise ValueError("Personal libraries require a bound agent; shared libraries have no binding")
        if bound_agent is not None and not bound_agent.strip():
            raise ValueError("An agent binding must be nonempty")
        Path(root).mkdir(parents=True, exist_ok=True)
        path = Path(root) / f"{sha(library_id.encode())}.sqlite3"
        db = sqlite3.connect(path, timeout=10)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            with db:
                db.execute("INSERT OR IGNORE INTO library VALUES(?,?,?,'ready',0)", (library_id, kind, bound_agent))
                old = db.execute("SELECT kind,bound,status FROM library WHERE id=?", (library_id,)).fetchone()
                if not old or old != (kind, bound_agent, "ready"):
                    raise ApiError(409, "existing_library", "The existing library has a different binding or status")
        finally:
            db.close()
        return cls(root, library_id)

    def close(self):
        self.db.close()

    @contextmanager
    def snapshot(self, *, agent=None, write=False):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            record = self.db.execute("SELECT * FROM library WHERE id=?", (self.library_id,)).fetchone()
            if write:
                if not record or record["status"] == "deleting":
                    raise library_not_found(self.library_id)
            else:
                library = (
                    {"kind": record["kind"], "boundAgentId": record["bound"], "status": record["status"]}
                    if record
                    else None
                )
                check_search_allowed(self.library_id, library, agent)
            yield record
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _meta(self, doc):
        row = self.db.execute(f"SELECT {METADATA} FROM document WHERE id=?", (identifier(doc),)).fetchone()
        return dict(row) if row else None

    def _layout(self, doc, expected=None):
        meta = self._meta(doc)
        if expected is not None:
            if (
                not is_visible(expected, meta)
                or meta["digest"] != expected.get("sourceSHA256")
                or meta["artifactDigest"] != expected.get("projectionSHA256")
            ):
                raise changed()
        elif not meta or not is_visible({"generation": meta["generation"]}, meta):
            raise document_not_found(doc)
        key = (doc, meta["generation"], meta["digest"], meta["artifactDigest"])
        if key not in self._layouts:
            body, artifact = self.db.execute("SELECT body,artifact FROM document WHERE id=?", (doc,)).fetchone()
            self._layouts[key] = Layout.load(meta, body, artifact)
            if len(self._layouts) > 64:
                self._layouts.popitem(last=False)
        self._layouts.move_to_end(key)
        return self._layouts[key]

    def _clear_doc_index(self, doc):
        self.db.execute("DELETE FROM passage_index WHERE rowid IN (SELECT rowid FROM passage WHERE doc=?)", (doc,))
        for table in ("passage", "rule_term", "heading_term"):
            self.db.execute(f"DELETE FROM {table} WHERE doc=?", (doc,))

    def _advance(self):
        self.db.execute("UPDATE library SET revision=revision+1 WHERE id=?", (self.library_id,))

    @staticmethod
    def _check_expected(meta, expected):
        if expected is not None and (meta["generation"] if meta else 0) != expected:
            raise changed()

    def publish(self, doc: str, file_name: str, data: bytes, *, expected_generation=None):
        doc = identifier(doc)
        name = safe_file_name(file_name)
        digest = sha(data)
        # A no-change import only hashes its input and reads the publication record.
        # The second comparison under the write lock handles overlapping issuers.
        with self.snapshot(write=True):
            meta = self._meta(doc)
            self._check_expected(meta, expected_generation)
            if meta and meta["activeGeneration"] and meta["digest"] == digest and meta["name"] == name:
                return {"documentId": doc, "generation": meta["generation"], "changed": False}
        built = Prepared.build(data, doc, name)
        artifact = packed({**built.artifact, "authority": built.authority})
        with self.snapshot(write=True):
            meta = self._meta(doc)
            self._check_expected(meta, expected_generation)
            if meta and meta["activeGeneration"] and meta["digest"] == digest and meta["name"] == name:
                return {"documentId": doc, "generation": meta["generation"], "changed": False}
            generation = meta["generation"] + 1 if meta else 1
            self._clear_doc_index(doc)
            self.db.execute(
                """INSERT INTO document(id,name,generation,activeGeneration,status,digest,artifactDigest,body,artifact)
                VALUES(?,?,?,?,'ready',?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                generation=excluded.generation,activeGeneration=excluded.activeGeneration,status='ready',
                digest=excluded.digest,artifactDigest=excluded.artifactDigest,body=excluded.body,artifact=excluded.artifact""",
                (doc, name, generation, generation, digest, sha(artifact.encode()), data, artifact),
            )
            slot = self._meta(doc)["slot"]
            for ordinal, (section, lo, hi) in enumerate(built.volumes):
                row = (slot << 32) + ordinal
                self.db.execute("INSERT INTO passage VALUES(?,?,?,?,?)", (row, doc, section.node, lo, hi))
                self.db.execute(
                    "INSERT INTO passage_index(rowid,path,body) VALUES(?,?,?)",
                    (row, " / ".join(section.path), section.document.read(lo, hi)),
                )
            terms = {term for entry in built.authority for term in lookup_terms(entry) | set(entry["links"])}
            self.db.executemany("INSERT INTO rule_term VALUES(?,?)", ((t, doc) for t in sorted(terms)))
            self.db.executemany("INSERT INTO heading_term VALUES(?,?)", ((t, doc) for t in sorted(built.heading_terms)))
            self._advance()
            return {"documentId": doc, "generation": generation, "changed": True}

    def retire(self, doc, *, expected_generation=None):
        with self.snapshot(write=True):
            meta = self._meta(doc)
            self._check_expected(meta, expected_generation)
            if not meta:
                raise document_not_found(doc)
            if meta["status"] == "deleting":
                return False
            self._clear_doc_index(doc)
            self.db.execute(
                "UPDATE document SET status='deleting',activeGeneration=NULL,body=NULL,artifact=NULL,"
                "digest=NULL,artifactDigest=NULL WHERE id=?",
                (doc,),
            )
            self._advance()
            return True

    def retire_library(self):
        with self.snapshot(write=True):
            self.db.execute("UPDATE library SET status='deleting',revision=revision+1 WHERE id=?", (self.library_id,))

    def manifest(self, doc, agent):
        with self.snapshot(agent=agent):
            layout = self._layout(doc)
            meta = layout.meta
            return {
                "libraryId": self.library_id,
                "documentId": doc,
                "fileName": meta["name"],
                "generation": meta["generation"],
                "originalBlobPath": original_blob_path(self.library_id, doc, meta["generation"], meta["name"]),
                "sourceSHA256": meta["digest"],
                "projectionSHA256": meta["artifactDigest"],
                "projection": layout.artifact,
            }

    def _handle(self, meta, node, lo, hi):
        return {
            "format": FORMAT,
            "libraryId": self.library_id,
            "documentId": meta["id"],
            "generation": meta["generation"],
            "sourceSHA256": meta["digest"],
            "projectionSHA256": meta["artifactDigest"],
            "nodeId": node,
            "startLine": lo,
            "endLine": hi,
        }

    def _read(self, handle):
        if not isinstance(handle, dict) or handle.get("format") != FORMAT or handle.get("libraryId") != self.library_id:
            raise ApiError(400, "invalid_reference", "Invalid source handle for this library")
        if type(handle.get("generation")) is not int:
            raise ApiError(400, "invalid_reference", "Expected an integer generation")
        layout = self._layout(handle.get("documentId"), expected=handle)
        section = layout.sections.get(handle.get("nodeId"))
        lo, hi = handle.get("startLine"), handle.get("endLine")
        if not section or type(lo) is not int or type(hi) is not int or not section.start <= lo <= hi <= section.end:
            raise ApiError(400, "invalid_reference", "Source range is outside the referenced node")
        if hi - lo >= READ_CHARS or sum(len(t) for t in section.document.lines[lo - 1 : hi]) > READ_CHARS:
            raise ApiError(400, "source_range_too_large", "Supply a smaller complete-line source range")
        return section.evidence(lo, hi)

    def bind(self, hit, agent):
        """Bind a generation-pinned Markdown hit with known, exact Unicode offsets to an original source handle."""
        with self.snapshot(agent=agent):
            if hit.get("libraryId") != self.library_id:
                raise ApiError(400, "invalid_reference", "The ranked hit belongs to another library")
            layout = self._layout(hit["documentId"])
            if (
                type(hit.get("generation")) is not int
                or hit["generation"] != layout.meta["generation"]
                or hit.get("sourceSHA256") != layout.meta["digest"]
            ):
                raise changed()
            location = hit["location"]
            low, high = location.get("charStart"), location.get("charEnd")
            if (
                type(low) is not int
                or type(high) is not int
                or low not in layout.boundaries
                or high not in layout.boundaries
                or high <= low
            ):
                raise ApiError(400, "unresolved_source", "Exact complete-line original coordinates are required")
            handle = self._handle(
                layout.meta, location.get("nodeId"), layout.boundaries[low], layout.boundaries[high] - 1
            )
            evidence = self._read(handle)
            if "text" in hit and hit["text"] != evidence["text"].removeprefix("\ufeff"):
                raise ApiError(400, "unresolved_source", "Ranked text differs from these original coordinates")
            return handle

    def read_many(self, handles, agent, *, library_revision=None):
        """Revalidate the entire packet in one read snapshot before serving its evidence."""
        with self.snapshot(agent=agent) as library:
            if library_revision is not None and library_revision != library["revision"]:
                raise ApiError(409, "library_changed", "Repeat retrieval against the active library")
            return [self._read(h) for h in handles]

    def _context(self, base, revision):
        identities = {s["document"] for s in base}
        terms = set()
        for s in base:
            terms.update(words(" ".join(s["heading_path"][1:])))
            terms.update(words(s["text"]))
            terms.update(code.casefold() for code in codes(s["text"] + " " + " ".join(s["heading_path"][1:])))
            terms.add(self._meta(s["document"])["name"])
        candidates = identities | {
            r[0] for r in values(self.db, "SELECT DISTINCT doc FROM rule_term WHERE term IN ({in})", terms)
        }
        key = revision, tuple(sorted(candidates))
        if key not in self._views:
            layouts = [self._layout(d) for d in sorted(candidates)]
            names = {name for lay in layouts for row in lay.artifact["authority"] for name in row["links"]}
            bindings = values(
                self.db,
                "SELECT name,min(id),count(*) FROM document WHERE name IN ({in}) "
                "AND activeGeneration IS NOT NULL GROUP BY name",
                names,
            )
            view = build_view(layouts, {name: doc for name, doc, count in bindings if count == 1})
            # A single-word subject which names several active documents cannot bind
            # even when those documents have no governing rows and were never loaded.
            unique_words = {r.subject[0] for r in view.rules if len(r.subject) == 1}
            for term, doc in values(self.db, "SELECT term,doc FROM heading_term WHERE term IN ({in})", unique_words):
                view.term_documents[term].add(doc)
            self._views[key] = view
            if len(self._views) > 4:
                self._views.popitem(last=False)
        self._views.move_to_end(key)
        return self._views[key]

    def _packet(self, query, base, revision, govern):
        if not isinstance(query, str) or not query.strip() or len(query) > QUERY_CHARS:
            raise ValueError("Invalid search query")
        result = list(base)
        if govern and base:
            context = self._context(base, revision)
            selected = context.attachments(base, query)
            covered = {(s["document"], n) for s in base for n in range(s["start_line"], s["end_line"] + 1)}
            result += [line.section.evidence(line.number, end) for line, end, _ in source_groups(selected, covered)]
        handles = [
            self._handle(self._meta(s["document"]), s["reference"].rsplit("#", 1)[1], s["start_line"], s["end_line"])
            for s in result
        ]
        return {
            "kind": "source_passages",
            "libraryRevision": revision,
            "rankedCount": len(base),
            "sources": result,
            "handles": handles,
        }

    def search(self, query, agent, *, govern=True):
        with self.snapshot(agent=agent) as lib:
            base = Library.search(self, query)["sources"]
            return self._packet(query, base, lib["revision"], govern)

    def attach(self, query, handles, agent):
        if not 1 <= len(handles) <= HITS:
            raise ValueError(f"Supply 1 to {HITS} ranked source handles")
        with self.snapshot(agent=agent) as lib:
            return self._packet(query, [self._read(h) for h in handles], lib["revision"], True)
