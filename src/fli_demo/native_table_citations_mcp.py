"""Cite original Office table rows and column labels using verified physical coordinates."""

from __future__ import annotations

import argparse
import io
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from .cell_citation_lookup import unwrap
from .compact_table_citations_mcp import ALIAS, ALIAS_ARG, COMPACT_HELP, CitationAliases, bound_target
from .file_library_import import verify
from .file_library_mcp import covered
from .native_source import load_map, sha
from .native_source_audit import split_cells
from .native_source_excel import typed_display
from .row_header_citations_mcp import annotated_sources
from .section_mcp import encoded, serve
from .tabular_library_mcp import TabularServer
from .worksheet_cell_receipts import path_for
from .worksheet_grid_mcp import ENTRY


@dataclass(frozen=True)
class NativeRow:
    document: str
    line: int
    headers: tuple[int, ...]
    physical_row: int
    section: str | int  # Excel sheet name or one-based Word table ordinal


def flat_rows(doc, profile):
    if profile["kind"] == "word":
        heads = {}
        for item in profile["lines"]:
            if item["kind"] != "tableRow":
                continue
            section = item["table"]
            if item["row"] == 1 and item["role"] == "header":
                heads[section] = item["line"]
            elif item["row"] > 1 and section in heads and item["role"] == "data":
                yield NativeRow(doc, item["line"], (heads[section],), item["row"], section)
    else:
        heads = [r for r in profile["ranges"] if r[5] == "header" and r[2] == profile["headerRow"]]
        if len(heads) != 1:
            return
        head = heads[0]
        for start, end, native, left, right, role, _ in profile["ranges"]:
            if role == "data" and (left, right) == tuple(head[3:5]):
                for n in range(start, end + 1):
                    yield NativeRow(doc, n, (head[0],), native + n - start, profile["sheet"])


def merged_paths(profile, sheet):
    """Require full physical coverage at EACH declared header layer, and distinguish repeated leaf labels."""
    first, last = profile["headerRows"]
    header_rows = range(first, last + 1)
    anchors = []
    for r in header_rows:
        for address in profile["cellRanges"][r - 1]:
            anchors.append((address, typed_display(sheet[address.split(":")[0]]), range_boundaries(address)))
    found = {}
    labels = set()
    for col, expected in profile["columnPaths"].items():
        path = path_for(col, header_rows, anchors)
        names = tuple(v.strip().casefold() for _, v in path)
        if not names or names in labels or [ref for ref, _ in path] != expected:
            return {}
        labels.add(names)
        found[col] = expected
    return found


class NativeTableCitationServer(TabularServer):
    """Open against a byte-verified original. Tokens are scoped to filename, revision and physical row."""

    def __init__(self, corpus: Path, originals: Path, max_calls=None, *, library_id=None):
        corpus, self.originals = Path(corpus), Path(originals)
        manifest = verify(self.originals, corpus.parent)
        super().__init__(corpus, max_calls=max_calls)
        self.library_id = str(self.originals.resolve()) if library_id is None else library_id
        if not isinstance(self.library_id, str) or not self.library_id.strip():
            raise ValueError("Supply a nonempty library identity")
        reserved = {
            alias
            for s in self.library.sections.values()
            for line in s.document.lines[s.start - 1 : s.end]
            for alias in re.findall(r"\bR[1-9][0-9]{0,11}\b", line)
        }
        self.citation_aliases = CitationAliases(reserved)
        self.tools["bind_answer_citations"] = (
            "Save the final answer and its original Office row targets.",
            {"answer": {"type": "string"}},
            ["answer"],
        )
        self.tools["open_row_citation"] = (
            "Open a durable native row citation, or an alias with its original answer binding.",
            {"citation": ALIAS_ARG, "binding": {"type": "object"}},
            ["citation"],
        )
        self.profiles = {}
        self.parsed = {}
        self.bindings = {}
        self.row_index = {}
        self.file_records = manifest["originals"]
        for doc, record in manifest["snapshots"].items():
            if record["kind"] == "merged-worksheet":
                profile = self.grid.grids[doc]
                filename = profile["workbook"]
                sheet = self._original(filename)[profile["worksheet"]]
                if not merged_paths(profile, sheet):
                    continue
                top, bottom = profile["headerRows"]
                rows = (
                    NativeRow(doc, int(n), tuple(range(top, bottom + 1)), int(n), sheet.title)
                    for n in profile["rowLabels"]
                )
            elif record["kind"] in {"word", "worksheet"}:
                profile = load_map(corpus.parent, doc)
                filename = profile["file"]
                rows = flat_rows(doc, profile)
            else:
                continue
            self.profiles[doc] = (filename, profile)
            for row in rows:
                if record["kind"] != "merged-worksheet":
                    physical = self.local.tables.get((doc, row.line))
                    if not physical or physical.number != row.headers[0]:
                        continue
                # A changed projection of the same native row gets fresh source spans at opening.
                identity = [
                    self.library_id,
                    filename,
                    self.file_records[filename]["sha256"],
                    row.section,
                    row.physical_row,
                ]
                token = "office-" + sha(encoded(identity).encode())[:24]
                if token in self.bindings:
                    raise ValueError("Duplicate native row identity")
                self.bindings[token] = row
                self.row_index[doc, row.line] = token

    def _original(self, name):
        raw = (self.originals / name).read_bytes()
        if sha(raw) != self.file_records[name]["sha256"]:
            raise ValueError(f"Original Office revision changed: {name}")
        if name not in self.parsed:
            src = io.BytesIO(raw)
            self.parsed[name] = (
                Document(src)
                if name.lower().endswith(".docx")
                else load_workbook(src, data_only=False, keep_links=False)
            )
        return self.parsed[name]

    def _open(self, token):
        if token not in self.bindings:
            raise ValueError("Unknown original Office row citation for the available sources")
        row = self.bindings[token]
        name, profile = self.profiles[row.document]
        book = self._original(name)
        mapped = (*row.headers, row.line)
        sources = [self.owners[row.document, n].evidence(n, n) for n in mapped]
        native = {"file": name, "sha256": self.file_records[name]["sha256"], "physicalRow": row.physical_row}
        if profile.get("kind") == "word":
            table = book.tables[row.section - 1]
            cells = []
            for number, source in zip((1, row.physical_row), sources, strict=True):
                values = [c.text for c in table.rows[number - 1].cells]
                if values != split_cells(source["text"].rstrip("\r\n")):
                    raise ValueError("Word source differs from cited original table")
                cells.append(
                    [{"address": f"T{row.section}:R{number}C{col}", "text": v} for col, v in enumerate(values, 1)]
                )
            native.update(table=row.section, headerCells=cells[0], dataCells=cells[1])
            native["columnHeaderPaths"] = [[x["address"]] for x in cells[0]]
        elif profile.get("kind") == "worksheet":
            sheet = book[profile["sheet"]]
            _, _, _, left, right, _, _ = next(r for r in profile["ranges"] if r[5] == "header")
            cells = []
            for number, source in zip((profile["headerRow"], row.physical_row), sources, strict=True):
                cols = [sheet.cell(number, c) for c in range(left, right + 1)]
                values = [typed_display(c) for c in cols]
                if values != split_cells(source["text"].rstrip("\r\n")):
                    raise ValueError("Worksheet source differs from cited original row")
                cells.append([{"address": c.coordinate, "text": v} for c, v in zip(cols, values, strict=True)])
            native.update(sheet=sheet.title, headerCells=cells[0], dataCells=cells[1])
            native["columnHeaderPaths"] = [[x["address"]] for x in cells[0]]
        else:
            sheet = book[profile["worksheet"]]
            cells = []
            for n, source in zip(mapped, sources, strict=True):
                refs = profile["cellRanges"][n - 1]
                # The original projection omits blanks. Every displayed value must match its physical cell.
                values = [(ref, typed_display(sheet[ref.split(":")[0]])) for ref in refs]

                if values != [(ref, json.loads(v)) for ref, v in ENTRY.findall(source["text"])]:
                    raise ValueError("Worksheet source differs from cited physical cells")
                cells.append([{"address": ref, "text": v} for ref, v in values])
            native.update(sheet=sheet.title, headerCells=[c for part in cells[:-1] for c in part], dataCells=cells[-1])
            native["columnHeaderPaths"] = [
                profile["columnPaths"][get_column_letter(range_boundaries(c["address"])[0])] for c in cells[-1]
            ]
        return {"kind": "native_table_row_with_headers", "citation": token, "sources": sources, "native": native}

    def call(self, name, args):
        if name == "bind_answer_citations":
            if not isinstance(args, dict) or set(args) != {"answer"}:
                raise ValueError("Supply only the final answer text")
            return self.citation_aliases.bind_answer(args["answer"])
        if name == "open_row_citation":
            if self.remaining == 0:
                raise ValueError("Retrieval allowance reached")
            if (
                not isinstance(args, dict)
                or set(args) not in ({"citation"}, {"citation", "binding"})
                or not isinstance(args["citation"], str)
            ):
                raise ValueError("Supply one original Office row citation")
            token = unwrap(args["citation"].strip())
            if ALIAS.fullmatch(token):
                token = bound_target(token, args.get("binding"))
            elif "binding" in args:
                raise ValueError("Supply a saved binding only with an alias")
            result = self._open(token)
            if self.remaining is not None:
                self.remaining -= 1
            return result
        packet = super().call(name, args)
        present = covered(packet.get("sources", []))
        ids = defaultdict(dict)
        for key in sorted(present):
            token = self.row_index.get(key)
            if token and all((key[0], n) in present for n in self.bindings[token].headers):
                ids[key[0]][str(key[1])] = token
        return {**packet, "rowCitations": self.citation_aliases.map_rows(ids)} if ids else packet

    def handle(self, message):
        reply = super().handle(message)
        if reply and (result := reply.get("result", {})):
            packet = result.get("structuredContent", {})
            if "rowCitations" in packet:
                result["content"] = [
                    {
                        "type": "text",
                        "text": encoded(
                            {
                                **{k: v for k, v in packet.items() if k != "rowCitations"},
                                "sources": annotated_sources(packet),
                                "citationGuide": COMPACT_HELP,
                            }
                        ),
                    }
                ]
            if message.get("method") == "initialize":
                result["instructions"] += " " + COMPACT_HELP
        return reply

    def close(self):
        for item in self.parsed.values():
            if hasattr(item, "close"):
                item.close()
        self.library.db.close()
        if self.grid:
            self.grid.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--originals", required=True, type=Path)
    parser.add_argument("--library-id", help="Stable library namespace; defaults to the original-files directory")
    parser.add_argument("--binding", type=Path, help="Original saved answer binding for --open R1")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--search")
    modes.add_argument("--open")
    modes.add_argument("--request", type=json.loads, help="Run a JSON list of MCP calls in one session")
    args = parser.parse_args()
    server = NativeTableCitationServer(args.corpus, args.originals, library_id=args.library_id)
    try:
        if args.search:
            packet = server.call("search_passages", {"query": args.search})
            print(COMPACT_HELP)
            for source in annotated_sources(packet):
                print(f"[{source['citation']}] {source['text']}", end="")
        elif args.open:
            params = {"citation": args.open}
            if args.binding:
                params["binding"] = json.loads(args.binding.read_text())
            print(encoded(server.call("open_row_citation", params)))
        elif args.request is not None:
            for req in args.request:
                print(encoded(server.call(req["name"], req["arguments"])))
        else:
            serve(server)
    finally:
        server.close()


if __name__ == "__main__":
    main()
