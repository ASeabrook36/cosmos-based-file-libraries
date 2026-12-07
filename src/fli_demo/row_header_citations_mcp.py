"""Search a local Markdown library and cite a table row together with its printed column headers.

Use --corpus DIRECTORY to serve MCP over stdio. Use --search QUESTION to view the same
row labels in a terminal and --open CITATION to reopen one in a separate process.
The corpus must contain the same source snapshots when reopening a citation.
"""

from __future__ import annotations

import argparse
import hashlib
import re
from collections import defaultdict
from pathlib import Path

from .cell_citation_lookup import unwrap
from .file_library_mcp import covered
from .section_mcp import encoded, serve
from .source_context import table_cells
from .tabular_library_mcp import TabularServer

ROW_CITATION = re.compile(r"row-[0-9a-f]{12}-[1-9][0-9]{0,11}")
ROW_HELP = "A bracketed row citation beside a table row opens that row and its original column headers together."


def annotated_sources(packet):
    """Produce a display copy. The raw source text and its coordinates remain intact in the MCP packet."""
    citations = packet.get("rowCitations", {})
    rows = []
    for source in packet["sources"]:
        labels = citations.get(source["document"], {})
        lines = source["text"].splitlines(keepends=True)
        for i, line in enumerate(lines):
            token = labels.get(str(source["start_line"] + i))
            if token:
                lines[i] = f"[{token}] {line}"
        rows.append({**source, "text": "".join(lines)})
    return rows


def display_packet(packet):
    if "rowCitations" not in packet:
        return packet
    return {
        **{k: v for k, v in packet.items() if k != "rowCitations"},
        "sources": annotated_sources(packet),
        "citationGuide": ROW_HELP,
    }


class RowHeaderServer(TabularServer):
    """Add a citation index over flat, single-header Markdown tables in one immutable library snapshot."""

    def __init__(self, corpus, max_calls=None):
        super().__init__(corpus, max_calls=max_calls)
        self.tools["open_row_citation"] = (
            "Open one row citation to inspect its original table header and data row.",
            {"citation": {"type": "string"}},
            ["citation"],
        )
        inventory = sorted({(s.document.name, s.document.sha256) for s in self.library.sections.values()})
        self.snapshot = hashlib.sha256(encoded(inventory).encode()).hexdigest()

        # The existing native readers retain physical header paths. A Markdown projection alone
        # cannot certify that a printed line accounts for all merged or hierarchical native headers.
        provenance = self.corpus.parent / "provenance"
        markdown = {
            doc
            for doc, _ in inventory
            if not (provenance / (doc + ".grid.json")).is_file() and not (provenance / (doc + ".json.gz")).is_file()
        }
        self.row_index = {}
        self.rows_by_token = {}
        eligible_headers = set()
        for header in {h.key: h for h in self.local.tables.values()}.values():
            if header.key[0] in markdown:
                labels = [label.casefold() for label in table_cells(header.text)]
                if all(labels) and len(set(labels)) == len(labels):
                    eligible_headers.add(header.key)
        for (doc, row), header in self.local.tables.items():
            if header.key not in eligible_headers:
                continue
            binding = [self.snapshot, doc, header.number, row]
            digest = hashlib.sha256(encoded(binding).encode()).hexdigest()[:12]
            token = f"row-{digest}-{row}"
            if token in self.rows_by_token:
                raise ValueError("Ambiguous table row citation in this library snapshot")
            self.row_index[doc, row] = token
            self.rows_by_token[token] = (doc, row)

    def _local_context(self, query):
        packet = super()._local_context(query)
        present = covered(packet["sources"])
        citations = defaultdict(dict)
        for key in sorted(present):
            token = self.row_index.get(key)
            if token and self.local.tables[key].key in present:
                doc, row = key
                citations[doc][str(row)] = token
        return {**packet, "rowCitations": dict(citations)} if citations else packet

    def call(self, name, args):
        if name != "open_row_citation":
            return super().call(name, args)
        if self.remaining == 0:
            raise ValueError("Retrieval allowance reached")
        if not isinstance(args, dict) or set(args) != {"citation"} or not isinstance(args["citation"], str):
            raise ValueError("Supply one table row citation")
        token = unwrap(args["citation"].strip())
        if not ROW_CITATION.fullmatch(token) or token not in self.rows_by_token:
            raise ValueError("Unknown table row citation in this library snapshot")
        doc, row = self.rows_by_token[token]
        header = self.local.tables[doc, row]
        if self.remaining is not None:
            self.remaining -= 1
        return {
            "kind": "table_row_with_headers",
            "citation": token,
            "sources": [
                header.section.evidence(header.number, header.number),
                self.owners[doc, row].evidence(row, row),
            ],
        }

    def handle(self, message):
        reply = super().handle(message)
        if reply and (result := reply.get("result", {})):
            packet = result.get("structuredContent", {})
            if "rowCitations" in packet:
                result["content"] = [{"type": "text", "text": encoded(display_packet(packet))}]
            if message.get("method") == "initialize":
                result["instructions"] += " " + ROW_HELP
        return reply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--search", metavar="QUESTION", help="print the citable search passages")
    mode.add_argument("--open", metavar="CITATION", help="print the original header and row")
    args = parser.parse_args()
    try:
        server = RowHeaderServer(args.corpus)
        if args.search is None and args.open is None:
            serve(server)
            return
        if args.search is not None:
            packet = display_packet(server.call("search_passages", {"query": args.search}))
        else:
            packet = server.call("open_row_citation", {"citation": args.open})
        if "citationGuide" in packet:
            print(packet["citationGuide"])
        for source in packet["sources"]:
            print(f"[{source['citation']}] " + " / ".join(source["heading_path"]))
            print(source["text"].rstrip("\r\n"))
    except (OSError, ValueError) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
