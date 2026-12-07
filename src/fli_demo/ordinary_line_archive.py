"""Retain a saved ordinary Markdown table citation and its original evidence in a trusted library."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from .compact_table_citations_mcp import fingerprint
from .table_answer_client import TableAnswerClient
from .table_evidence_archive import TableEvidenceArchive, doc_key

FORMAT = "fli-ordinary-line-evidence-v1"
ID = re.compile(r"lineclick-[0-9a-f]{64}")


def row_target(document_key, header, number):
    guard = fingerprint(["table-row-v1", document_key, header, number])[:24]
    return f"table1-{document_key}-{number}-{guard}"


class OrdinaryLineArchive(TableEvidenceArchive):
    """Keep only confirmed evidence targets. Applications retain their own unchanged answer text."""

    def __init__(self, path, library_id, *, allow_revision=None):
        super().__init__(path, library_id, layout="shared", allow_revision=allow_revision)

    def _id(self, fields):
        return "lineclick-" + fingerprint([FORMAT, self.library_id, fields])

    def save_lines(self, client, binding):
        if client.library_id != self.library_id:
            raise ValueError("The answering client and archive must use the same trusted library")
        if (
            not isinstance(binding, dict)
            or not isinstance(binding.get("answer"), str)
            or not isinstance(binding.get("links"), list)
            or not binding["links"]
        ):
            raise ValueError("Supply an ordinary answer binding with at least one eligible table link")
        if any(not isinstance(link, dict) or link.get("format") != "markdown" for link in binding["links"]):
            raise ValueError("Only ordinary Markdown table links can be retained in this archive")
        # A plain digest can be recomputed by a caller. Rebind using trusted source packets to validate
        # the original offsets, filename, row range, revision, source visibility and all eligible links.
        fresh = client.bind(binding["answer"])
        if fingerprint(fresh) != fingerprint(binding):
            raise ValueError("The saved binding does not match this answer's delivered evidence")
        answer_digest = hashlib.sha256(binding["answer"].encode()).hexdigest()
        result = []
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction(write=True):
            for n, link in enumerate(fresh["links"], 1):
                opened = client.open(fresh, n)
                head, target = opened["header"], link["target"]
                doc = target["document"]
                key = fingerprint(["table-source-v1", self.library_id, doc, target["revision"]])
                self._ensure_revision(key, head)
                header_id = f"header-{key}-{head['start_line']}"
                self._put(header_id, "header", {"evidence": head})
                targets = []
                joined = []
                for number in range(target["first"], target["last"] + 1):
                    row = client.markdown.context.owners[doc, number].evidence(number, number)
                    token = row_target(key, head["start_line"], number)
                    self._put(token, "row", {"evidence": row, "headerId": header_id})
                    targets.append(token)
                    joined.append(row["text"])
                if "".join(joined) != opened["row"]["text"]:
                    raise ValueError("Retained rows differ from the original cited passage")
                location = {"number": n, "start": link["start"], "end": link["end"], "reference": link["reference"]}
                fields = {
                    **location,
                    "bindingSHA256": fresh["bindingSHA256"],
                    "answerSHA256": answer_digest,
                    "targets": targets,
                }
                click_id = self._id(fields)
                self._put(click_id, "ordinaryLine", fields)
                result.append({**location, "id": click_id})
        return {
            "kind": "retained_table_lines",
            "offsetUnit": "unicode_code_points",
            "libraryId": self.library_id,
            "answerSHA256": answer_digest,
            "bindingSHA256": fresh["bindingSHA256"],
            "links": result,
        }

    def open_line(self, click_id):
        if not isinstance(click_id, str) or ID.fullmatch(click_id) is None:
            raise ValueError("Supply a retained ordinary line citation ID")
        self.last_reads.clear()
        self.last_bytes = 0
        with self.transaction():
            record = self._get(click_id, "ordinaryLine")
            fields = {k: v for k, v in record.items() if k not in ("id", "kind", "libraryId")}
            targets = fields["targets"]
            if self._id(fields) != click_id or not isinstance(targets, list) or not 1 <= len(targets) <= 40:
                raise ValueError("Retained citation manifest does not match its ID")
            # The ordinary archive uses the same source-revision ACL, row guard and exact governing
            # header as a canonical compact citation. Reuse them only within this read snapshot.
            first = self._evidence(targets[0])
            header, row = first["sources"]
            key = doc_key(targets[0])
            h, lo = header["start_line"], row["start_line"]
            doc = row["document"]
            words = [row["text"]]
            for number, token in enumerate(targets[1:], lo + 1):
                if token != row_target(key, h, number):
                    raise ValueError("Citation rows must be consecutive under one pinned header")
                item = self._get(token, "row")
                part = item["evidence"]
                expected = {
                    **row,
                    "start_line": number,
                    "end_line": number,
                    "citation": f"{doc}:L{number}-L{number}",
                    "text": part["text"],
                }
                if item["headerId"] != f"header-{key}-{h}" or part != expected:
                    raise ValueError("Retained row belongs to a different table, document, or revision")
                words.append(part["text"])
            hi = lo + len(targets) - 1
            combined = {**row, "end_line": hi, "citation": f"{doc}:L{lo}-L{hi}", "text": "".join(words)}
            return {
                "kind": "retained_ordinary_table_lines",
                "offsetUnit": "unicode_code_points",
                "id": click_id,
                "libraryId": self.library_id,
                **{k: v for k, v in fields.items() if k != "targets"},
                "canonicalRows": targets,
                "header": header,
                "row": combined,
            }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, required=True)
    cli.add_argument("--library-id", required=True, help="Trusted library selected by the application")
    sub = cli.add_subparsers(dest="action", required=True)
    save = sub.add_parser("save", help="Reproduce the original searches and retain verified table links")
    save.add_argument("--corpus", type=Path, required=True)
    save.add_argument("--binding", type=Path, required=True, help="JSON emitted by TableAnswerClient.bind")
    save.add_argument(
        "--search", action="append", required=True, help="Original search query in answer order; may repeat"
    )
    open_cmd = sub.add_parser("open", help="Open a retained row range and its original header without live files")
    open_cmd.add_argument("id")
    revoke = sub.add_parser("revoke", help="Revoke access to the source revision identified by a canonical row")
    revoke.add_argument("canonical_row")
    args = cli.parse_args()
    try:
        with OrdinaryLineArchive(args.db, args.library_id) as archive:
            if args.action == "save":
                with TableAnswerClient(args.corpus, args.library_id) as client:
                    for q in args.search:
                        client.search(q)
                    result = archive.save_lines(client, json.loads(args.binding.read_bytes()))
            elif args.action == "open":
                result = archive.open_line(args.id)
            else:
                archive.set_revision_access(args.canonical_row, allowed=False)
                result = {"revokedRevision": doc_key(args.canonical_row)}
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, PermissionError, OSError, sqlite3.Error) as err:
        cli.exit(2, f"{err}\n")


if __name__ == "__main__":
    main()
