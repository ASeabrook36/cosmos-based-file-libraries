"""Serve persisted worksheet cells within the scope and revision of an existing local file library."""

import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote

from .context_projection_records import sha
from .file_library_mcp import covered
from .section_mcp import encoded
from .tabular_library_mcp import TabularServer
from .worksheet_cells_mcp import ARRAY, PAGE, strings
from .worksheet_grid_mcp import words
from .worksheet_store import FORMAT, WorksheetStore, hashed, printed

TOOL = "read_worksheet_cells"
PAGE_BYTES = 64 * 1024
ATTACHMENT_BYTES = 12 * 1024


class WorksheetBudgetExceeded(ValueError):
    pass


def binding(grid, lines):
    """Compute the store generation from this independent citable snapshot and its native metadata."""

    def cells(n):
        return printed(lines[n - 1].rstrip("\r\n"))

    start, end = grid["headerRows"]
    header = {
        "keyColumn": grid["keyColumn"],
        "context": [
            {"role": role, "row": n, "cells": cells(n)}
            for role, ns in [("title", grid["titleRows"]), ("date", grid["dateRows"])]
            for n in ns
        ],
        "columns": grid["columnPaths"],
        "labels": {c: v for n in range(start, end + 1) for c, v in cells(n).items()},
    }
    source = {
        "workbook": grid["workbook"],
        "workbookSHA256": grid["workbookSHA256"],
        "worksheet": grid["worksheet"],
        "snapshot": grid["workbook"] + ".md",
        "sourceSHA256": grid["sourceSHA256"],
    }
    return source, header, hashed([FORMAT, source, header])


class StoredWorksheetServer(TabularServer):
    def __init__(self, corpus, path, library):
        super().__init__(corpus, "tabular")
        self.store = WorksheetStore(path)
        try:
            self.store.db.execute("PRAGMA query_only=ON")
            if self.store.library != library:
                raise ValueError("Worksheet store belongs to a different logical library")
            if not self.grid or not self.grid.grids:
                raise ValueError("Selected corpus has no native worksheets with declared header coordinates")
            manifest_path = self.corpus.parent / "provenance" / "library.json"
            manifest = json.loads(manifest_path.read_bytes()) if manifest_path.is_file() else None
            self.bindings = {}
            for doc, g in self.grid.grids.items():
                source = self.owners[doc, 1].document
                book = g["workbook"]
                if (
                    Path(book).name != book
                    or doc not in {book + ".md", quote(book, safe=".-_") + ".md"}
                    or source.sha256 != g["sourceSHA256"]
                ):
                    raise ValueError("Selected worksheet view and native workbook identity disagree")
                if manifest is not None:
                    record = manifest["snapshots"][doc]
                    if (
                        record["source"] != book
                        or record["sha256"] != source.sha256
                        or manifest["originals"][book]["sha256"] != g["workbookSHA256"]
                    ):
                        raise ValueError("Original workbook hash or view differs from the import manifest")
                else:
                    original = self.corpus.parent / "originals" / book
                    if original.is_file() and (
                        original.is_symlink() or sha(original.read_bytes()) != g["workbookSHA256"]
                    ):
                        raise ValueError("Native workbook bytes differ from the selected worksheet map")
                self.bindings[doc] = binding(g, source.lines)
        except BaseException:
            self.store.close()
            raise
        self.tools[TOOL] = (
            "Read stored worksheet cells for one listed workbook and exact printed row label. Physical column "
            "letters and printed header filters are optional. Each returned value has an ordered header path and "
            "source evidence. Continue a page with nextOffset and its revision.",
            {
                "row": {"type": "string", "minLength": 1, "maxLength": 120},
                "workbooks": {**ARRAY, "maxItems": 1, "items": {"type": "string", "enum": sorted(self.bindings)}},
                "columns": {**ARRAY, "items": {"type": "string", "pattern": "^[A-Za-z]{1,3}$"}},
                "header_filters": ARRAY,
                "offset": {"type": "integer", "minimum": 0},
                "expected_revision": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            },
            ["row", "workbooks"],
        )

    def read_cells(self, args):
        _, props, required = self.tools[TOOL]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Provide a printed row and one listed workbook")
        books = strings(args, "workbooks")
        if len(books) != 1 or books[0] not in self.bindings:
            raise ValueError("Choose one workbook listed for this corpus")
        doc = books[0]
        label = args["row"]
        if not isinstance(label, str) or len(label) > 120 or not words(label):
            raise ValueError("Provide a printed row label within 120 characters")
        columns = [c.upper() for c in strings(args, "columns")]
        filters = [set(words(v)) for v in strings(args, "header_filters")]
        offset = args.get("offset", 0)
        if type(offset) is not int or offset < 0 or any(not f for f in filters):
            raise ValueError("Provide a nonnegative page offset and nonempty header filters")
        source, header, revision = self.bindings[doc]
        if any(c not in header["columns"] or not re.fullmatch(r"[A-Z]{1,3}", c) for c in columns):
            raise ValueError("Choose physical column letters printed in this worksheet")
        if "expected_revision" in args and args["expected_revision"] != revision:
            raise ValueError("Requested worksheet revision differs from the selected corpus")
        try:
            data = self.store.get(source["workbook"], label, expected_revision=revision, columns=columns)
        except KeyError as error:
            raise ValueError("Selected workbook has no published worksheet generation in this store") from error
        except sqlite3.Error as error:
            raise ValueError("Could not read the selected worksheet store") from error
        if data["source"] != source or data["revision"] != revision:
            raise ValueError("Stored native source or view differs from the selected corpus")
        matches = data["matches"]
        g = self.grid.grids[doc]
        # A missing store item cannot silently turn a known positive row into a negative result.
        expected = sorted(n for name, n in self.grid.postings.get(words(label), ()) if name == doc)
        if [r["nativeRow"] for r in matches] != expected or data["context"] != (header["context"] if matches else []):
            raise ValueError("Stored row membership, title or date differs from the selected source")
        all_cells = []
        for row in matches:
            n = row["nativeRow"]
            original = printed(self.owners[doc, n].document.lines[n - 1].rstrip("\r\n"))
            if row["rowLabel"] != {"address": g["keyColumn"] + str(n), "value": g["rowLabels"][str(n)]}:
                raise ValueError("Stored row label differs from the selected source")
            promised = [c for c in g["columnPaths"] if not columns or c in columns]
            if list(row["values"]) != promised:
                raise ValueError("Stored column order differs from the selected source")
            for c, record in row["values"].items():
                address = c + str(n)
                refs = g["columnPaths"][c]
                headers = [header["labels"][ref] for ref in refs]
                truth = [{"range": r, "text": t} for r, t in zip(refs, headers, strict=True)]
                if (record["address"], record["value"], record["headerPath"]) != (
                    address,
                    original.get(address),
                    truth,
                ):
                    raise ValueError("Stored cell or header path differs from its original view")
                if c == g["keyColumn"] or (filters and not any(f <= set(words(" ".join(headers))) for f in filters)):
                    continue
                all_cells.append(
                    (
                        n,
                        {
                            "workbook": doc,
                            "cell": address,
                            "row": row["rowLabel"]["value"],
                            "headers": headers,
                            "headerCells": refs,
                            "value": record["value"],
                            "citation": f"{doc}:L{n}",
                        },
                    )
                )
        if offset > len(all_cells):
            raise ValueError("Cell offset exceeds the result count")
        page = all_cells[offset : offset + PAGE]
        scope = [*g["titleRows"], *range(g["headerRows"][0], g["headerRows"][1] + 1), *g["dateRows"]]
        locs = {(doc, n) for n in scope} if matches else set()
        locs.update((doc, n) for n, _ in page)
        result = {
            "kind": "worksheet_cells",
            "matchingRows": len(matches),
            "matchingCells": len(all_cells),
            "nextOffset": offset + len(page) if offset + len(page) < len(all_cells) else None,
            "cells": [c for _, c in page],
            "sources": self.grid._sources(locs),
            "worksheetStore": {
                "library": self.store.library,
                "layout": self.store.mode,
                "document": doc,
                "revision": revision,
                "source": data["source"],
                "context": data["context"],
                "pointReads": dict(self.store.last_reads),
                "itemBytes": self.store.last_bytes,
            },
        }
        if matches and not all_cells:
            result["availableColumns"] = {
                doc: {
                    col: [header["labels"][ref] for ref in path]
                    for col, path in g["columnPaths"].items()
                    if col != g["keyColumn"]
                }
            }
        if len(encoded(result).encode()) > PAGE_BYTES:
            raise WorksheetBudgetExceeded("Worksheet evidence exceeds the size budget; request fewer columns")
        return result

    def call(self, name, args):
        if name == TOOL:
            packet = self.read_cells(args)
            for r in packet["sources"]:
                self.history[r["citation"]] = (r, "")
            return packet
        packet = super().call(name, args)
        info = packet.get("indexedRows", {})
        rows = info.get("rows", [])
        if (
            name != "search_passages"
            or info.get("kind") != "printed_worksheet_row"
            or len(rows) != 1
            or info.get("matchedRows") != 1
            or info.get("includedRows") != 1
        ):
            return packet
        doc = rows[0]["rowCitation"].rsplit(":L", 1)[0]
        lookup = {"row": rows[0]["printedLabel"], "workbooks": [doc]}
        if len(self.grid.grids[doc]["columnPaths"]) - 1 > PAGE:
            return {**packet, "worksheetReadMore": {"name": TOOL, "arguments": lookup}}
        try:
            evidence = self.read_cells(lookup)
        except WorksheetBudgetExceeded:
            return {**packet, "worksheetReadMore": {"name": TOOL, "arguments": lookup}}
        if not covered(evidence["sources"]) <= covered(packet["sources"]):
            return {**packet, "worksheetReadMore": {"name": TOOL, "arguments": lookup}}
        attachment = {
            "cells": evidence["cells"],
            "sourceCitations": [s["citation"] for s in evidence["sources"]],
            **evidence["worksheetStore"],
        }
        if len(encoded(attachment).encode()) > ATTACHMENT_BYTES:
            return {**packet, "worksheetReadMore": {"name": TOOL, "arguments": lookup}}
        return {**packet, "storedWorksheet": attachment}
