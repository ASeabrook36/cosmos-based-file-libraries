"""Archive saved table citations as immutable local items addressed by (libraryId, id)."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from .cell_citation_lookup import LINE_REF, unwrap
from .compact_table_citations_mcp import ALIAS, PARTS, TARGET, CompactRowServer, fingerprint, groups, render_binding
from .context_projection_records import packed, sha

FORMAT = "fli-table-answer-archive-v1"
DDL = """
CREATE TABLE IF NOT EXISTS archive_config (singleton INTEGER PRIMARY KEY CHECK(singleton=1), format TEXT, layout TEXT);
CREATE TABLE IF NOT EXISTS archive_item (
  libraryId TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL, digest TEXT NOT NULL, body BLOB NOT NULL,
  PRIMARY KEY (libraryId,id)
) WITHOUT ROWID;
"""


def doc_key(citation):
    match = TARGET.fullmatch(citation) if isinstance(citation, str) else None
    if not match:
        raise ValueError("Supply a canonical table citation")
    return match[1]


class TableEvidenceArchive:
    """Local trusted-library view. An optional host callback authorizes a specific file revision on every access."""

    def __init__(self, path, library_id, *, layout="shared", allow_revision=None):
        if not isinstance(library_id, str) or not library_id.strip() or layout not in ("shared", "inline"):
            raise ValueError("Choose a nonempty trusted library ID and a supported storage layout")
        self.library_id = library_id
        self.layout = layout
        self.allow_revision = allow_revision
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.last_reads = Counter()
        self.last_bytes = 0
        try:
            self.db.executescript(DDL)
            with self.transaction(write=True):
                self.db.execute("INSERT OR IGNORE INTO archive_config VALUES (1,?,?)", (FORMAT, layout))
                if self.db.execute("SELECT format,layout FROM archive_config WHERE singleton=1").fetchone() != (
                    FORMAT,
                    layout,
                ):
                    raise ValueError("Unsupported archive format or a different storage layout")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    @contextmanager
    def transaction(self, *, write=False):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _get(self, key, kind, *, optional=False):
        self.last_reads[kind] += 1
        row = self.db.execute(
            "SELECT digest,body FROM archive_item WHERE libraryId=? AND id=?", (self.library_id, key)
        ).fetchone()
        if row is None:
            if optional:
                return None
            raise KeyError("Archive item missing from this library")
        digest, raw = row
        if sha(raw) != digest:
            raise ValueError("Archive item checksum mismatch")
        self.last_bytes += len(raw)
        item = json.loads(raw)
        if (item["libraryId"], item["id"], item["kind"]) != (self.library_id, key, kind):
            raise ValueError("Archive item identity mismatch")
        return item

    def _put(self, key, kind, body, *, replace=False):
        item = {"libraryId": self.library_id, "id": key, "kind": kind, **body}
        raw = packed(item).encode()
        digest = sha(raw)
        if replace:
            cursor = self.db.execute(
                "UPDATE archive_item SET digest=?,body=? WHERE libraryId=? AND id=? AND kind=?",
                (digest, raw, self.library_id, key, kind),
            )
            if cursor.rowcount != 1:
                raise ValueError("Cannot change a missing archive revision")
            return
        cur = self.db.execute(
            "INSERT OR IGNORE INTO archive_item VALUES(?,?,?,?,?)", (self.library_id, key, kind, digest, raw)
        )
        if cur.rowcount == 0 and self._get(key, kind) != item:
            raise ValueError("Existing immutable archive contents conflict")

    def _check_policy(self, revision, *, allow_revoked=False):
        if revision["access"] != "allowed" and not allow_revoked:
            raise PermissionError("Access to this source revision has been revoked")
        if self.allow_revision is not None and not self.allow_revision(
            self.library_id, revision["document"], revision["sourceSHA256"]
        ):
            raise PermissionError("The host denied access to this source revision")

    def _ensure_revision(self, key, header):
        revision_id = "rev-" + key
        expected = {"document": header["document"], "sourceSHA256": header["source_sha256"]}
        if key != fingerprint(["table-source-v1", self.library_id, expected["document"], expected["sourceSHA256"]]):
            raise ValueError("Citation refers to another source revision or library")
        rec = self._get(revision_id, "revision", optional=True)
        if rec is None:
            self._check_policy({**expected, "access": "allowed"})
            self._put(revision_id, "revision", {**expected, "access": "allowed"})
        else:
            self._check_policy(rec)
            if any(rec[k] != v for k, v in expected.items()):
                raise ValueError("Revision identity mismatch")
        return revision_id

    def save(self, reader, binding):
        """Archive only the sources linked from the verified saved binding, in one transaction."""
        if reader.library_id != self.library_id:
            raise ValueError("The live reader and the trusted archive library must match")
        if not isinstance(binding, dict) or not isinstance(binding.get("answer"), str):
            raise ValueError("Supply a bound table answer")
        links = binding.get("citations")
        if (
            not isinstance(links, dict)
            or not links
            or binding.get("unresolved")
            or not all(
                isinstance(a, str) and ALIAS.fullmatch(a) and isinstance(t, str) and TARGET.fullmatch(t)
                for a, t in links.items()
            )
            or render_binding(binding["answer"], links) != binding
        ):
            raise ValueError("Invalid answer binding or no table citations")
        if any(
            LINE_REF.fullmatch(part)
            for group in groups(binding["answer"])
            for part in PARTS.split(group[0][1:-1].strip())
        ):
            raise ValueError("This archive requires every citation group to refer to a bound table row")
        # Derive the answer id on the server; ids are stable on retries and isolated per library.
        aid = "answer-" + fingerprint([FORMAT, self.library_id, binding["bindingSHA256"]])
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction(write=True):
            revisions = set()
            headers = set()
            for token in sorted(set(links.values())):
                key = doc_key(token)
                header, row = reader.call("open_row_citation", {"citation": token})["sources"]
                # Verify the source, row and exact header again when opening the stored item.
                if key not in revisions:
                    self._ensure_revision(key, header)
                    revisions.add(key)
                hid = f"header-{key}-{header['start_line']}"
                if self.layout == "shared" and hid not in headers:
                    self._put(hid, "header", {"evidence": header})
                    headers.add(hid)
                fields = {"headerId": hid} if self.layout == "shared" else {"header": header}
                self._put(token, "row", {"evidence": row, **fields})
            self._put(
                aid,
                "answer",
                {
                    "answer": binding["answer"],
                    "citations": dict(sorted(links.items())),
                    "bindingSHA256": binding["bindingSHA256"],
                },
            )
        return aid

    def _answer(self, answer_id):
        if not isinstance(answer_id, str) or not re.fullmatch(r"answer-[0-9a-f]{64}", answer_id):
            raise ValueError("Supply a saved answer id")
        record = self._get(answer_id, "answer")
        binding = render_binding(record["answer"], record["citations"])
        if binding["bindingSHA256"] != record["bindingSHA256"] or answer_id != "answer-" + fingerprint(
            [FORMAT, self.library_id, binding["bindingSHA256"]]
        ):
            raise ValueError("Saved answer binding changed")
        return binding

    def open_answer(self, answer_id):
        """Before returning answer text check every referenced source revision in the same read snapshot."""
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction():
            binding = self._answer(answer_id)
            for key in sorted({doc_key(t) for t in binding["citations"].values()}):
                self._check_policy(self._get("rev-" + key, "revision"))
            return binding

    def _evidence(self, token):
        key = doc_key(token)
        policy = self._get("rev-" + key, "revision")
        self._check_policy(policy)
        item = self._get(token, "row")
        row = item["evidence"]
        if self.layout == "shared":
            hdr = self._get(item["headerId"], "header")
            header = hdr["evidence"]
            if hdr["id"] != f"header-{key}-{header['start_line']}":
                raise ValueError("Archive header identity mismatch")
        else:
            header = item["header"]
        if (
            not all(
                (r["document"], r["source_sha256"]) == (policy["document"], policy["sourceSHA256"])
                and r["end_line"] == r["start_line"]
                for r in (row, header)
            )
            or fingerprint(["table-source-v1", self.library_id, policy["document"], policy["sourceSHA256"]]) != key
        ):
            raise ValueError("Archive source and revision disagree")
        r, h = row["start_line"], header["start_line"]
        check = fingerprint(["table-row-v1", key, h, r])[:24]
        if token != f"table1-{key}-{r}-{check}" or not 0 < h < r:
            raise ValueError("Archive row and governing header do not match the citation")
        return {"kind": "table_row_with_headers", "citation": token, "sources": [header, row]}

    def open(self, *, citation, answer_id=None):
        """Open a canonical target directly, or a saved short alias in its explicitly supplied answer."""
        if not isinstance(citation, str):
            raise ValueError("Supply a saved row citation")
        value = unwrap(citation.strip())
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction():
            if answer_id is not None:
                binding = self._answer(answer_id)
                if not ALIAS.fullmatch(value) or value not in binding["citations"]:
                    raise ValueError("The row alias does not belong to this saved answer")
                value = binding["citations"][value]
            return self._evidence(value)

    def set_revision_access(self, citation, *, allowed):
        """Local operator policy control. A later save cannot reinstate a revoked revision."""
        if type(allowed) is not bool:
            raise ValueError("Choose whether this revision can be read")
        key = "rev-" + doc_key(citation)
        with self.transaction(write=True):
            rec = self._get(key, "revision")
            self._get(citation, "row")
            if allowed:
                self._check_policy(rec, allow_revoked=True)
            self._put(
                key,
                "revision",
                {
                    "document": rec["document"],
                    "sourceSHA256": rec["sourceSHA256"],
                    "access": "allowed" if allowed else "revoked",
                },
                replace=True,
            )

    def inventory(self):
        """Measurement only. Reopening an answer or citation uses primary-key point reads."""
        return {
            kind: {"items": n, "bytes": b}
            for kind, n, b in self.db.execute(
                "SELECT kind,count(*),sum(length(body)) FROM archive_item WHERE libraryId=? GROUP BY kind",
                (self.library_id,),
            )
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--library-id", required=True, help="Trusted namespace routed by the host")
    args = parser.add_subparsers(dest="action", required=True)
    save = args.add_parser("save", help="Archive a binding with the original shared header and row")
    save.add_argument("--corpus", type=Path, required=True)
    save.add_argument("--binding", type=Path, required=True)
    show = args.add_parser("answer", help="Return a saved answer after checking its source revisions")
    show.add_argument("answer_id")
    open_cmd = args.add_parser("open", help="Open a canonical receipt or an answer's short citation")
    open_cmd.add_argument("citation")
    open_cmd.add_argument("--answer-id")
    revoke = args.add_parser("revoke", help="Refuse further reads of this table source revision")
    revoke.add_argument("citation", help="A canonical citation to a row of the revision")
    opts = parser.parse_args()
    try:
        with TableEvidenceArchive(opts.db, opts.library_id) as archive:
            if opts.action == "save":
                reader = CompactRowServer(opts.corpus, library_id=opts.library_id)
                try:
                    value = {"answerId": archive.save(reader, json.loads(opts.binding.read_bytes()))}
                finally:
                    reader.library.db.close()
                    if reader.grid:
                        reader.grid.db.close()
            elif opts.action == "answer":
                value = archive.open_answer(opts.answer_id)
            elif opts.action == "open":
                value = archive.open(citation=opts.citation, answer_id=opts.answer_id)
            else:
                archive.set_revision_access(opts.citation, allowed=False)
                value = {"revokedRevision": doc_key(opts.citation)}
            print(json.dumps(value, indent=2, ensure_ascii=False))
    except (ValueError, KeyError, PermissionError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
