"""Read-only, local MCP demo for a snapshot of an extracted file library."""

import argparse
import hashlib
import json
from contextlib import ExitStack
from copy import copy
from pathlib import Path

from demo.library_transfer.adaptive.reader import LibraryReader
from demo.library_transfer.allocator import CompactReader
from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.citations import TableCitations
from demo.library_transfer.evidence_menu.serving import RankedRangeReader
from demo.library_transfer.link_reach.gate import TitleLinkGate
from demo.library_transfer.raw_controls import ARMS as RAW_ARMS
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import HEADING, clean
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.title_links.reader import Links
from fli_demo.section_mcp import Server, serve

STRING = {"type": "string", "minLength": 1}
QUERY = {"type": "string", "minLength": 1, "maxLength": 4000}
BUDGET = {"type": "integer", "minimum": 48, "maximum": 6000}
INT = {"type": "integer", "minimum": 0}
TOOLS = {
    "search_library": (
        "Find original evidence in the library. A document argument scopes ranking to a known file.",
        {"query": QUERY, "document": STRING, "max_tokens": BUDGET},
        ["query"],
    ),
    "open_table_citation": (
        "Open an original table row together with its explicitly declared column headers.",
        {"citation": STRING},
        ["citation"],
    ),
    "list_sections": (
        "List original headings and reading costs for a returned file at its returned revision.",
        {"document": STRING, "revision": STRING, "offset": INT},
        ["document", "revision"],
    ),
    "read_section": (
        "Read original source from a section in the same revision. Optionally start at a specific source line.",
        {
            "document": STRING,
            "revision": STRING,
            "section": INT,
            "start_line": {"type": "integer", "minimum": 1},
            "max_tokens": BUDGET,
        },
        ["document", "revision", "section"],
    ),
}


def verified_link_index(engine):
    # The frozen experimental index accepts any supplied title, including a file stem.
    # In the selective product path, only titles found in original headings are destinations.
    original_titles = {
        doc: engine.titles[doc] if any((m := HEADING.match(line)) and len(m[1]) == 1 for line in lines) else ""
        for doc, lines in engine.lines.items()
    }
    view = copy(engine)
    view.titles = original_titles
    return Links(view)


class RetrievalServer(Server):
    def __init__(self, library, corpus, strategy, adaptive=None):
        self.ready = self.initialized = False
        self.tools = TOOLS
        self.library = library
        self.adaptive = adaptive
        self.corpus = corpus
        self.strategy = strategy
        self.engine = library.global_index
        self.raw_readers = {}
        self.range_readers = {}
        self.table_readers = {}
        self.table_citations = TableCitations(self.engine)
        if strategy == "source_context":
            from demo.library_transfer.eval.financial_table_service import VerifiedTableRows

            for doc in self.engine.digests:
                reader = VerifiedTableRows.try_build(self.engine, doc, allow_trailing_prose=True)
                if reader is not None:
                    self.table_readers[doc] = reader
                    self.table_citations.add_grid(doc, reader.header_line_numbers, reader.data_line_numbers)
        self.link_gate = TitleLinkGate(self.engine) if strategy in {"linked_when_named", "source_context"} else None
        self.link_readers = {None: Links(self.engine)} if strategy in {"named", "linked"} else {}
        if self.link_gate is not None:
            if self.link_gate.connected:
                self.link_readers[None] = verified_link_index(self.engine)
            desc, props, required = TOOLS["search_library"]
            self.tools = {
                **TOOLS,
                "search_library": (
                    desc + " For a follow-up, pass the initial user question in original_query.",
                    {**props, "original_query": QUERY},
                    required,
                ),
            }
        self.catalogued = {r["document"] for r in library.catalog}
        if strategy == "source_context":
            self.tools = {
                **self.tools,
                "search_table_rows": (
                    "Read only the leading numeric table of a known file, including its source headers. "
                    "Use search_library for questions that also need the surrounding prose.",
                    {"query": QUERY, "document": STRING, "max_tokens": BUDGET},
                    ["query", "document"],
                ),
            }

    def close(self):
        for reader in self.table_readers.values():
            reader.close()
        self.table_readers.clear()
        for reader in (*self.raw_readers.values(), *self.range_readers.values(), *self.link_readers.values()):
            reader.close()
        self.raw_readers.clear()
        self.range_readers.clear()
        self.link_readers.clear()

    def _compact_table(self, query, doc, cap):
        table = self.table_readers.get(doc)
        if table is None:
            return None
        packet = table.packet(query, cap, self.engine.digests[doc])
        if packet and packet["sources"]:
            return {
                **self._view(packet),
                "readingStrategy": "table_rows",
                "headerSource": {
                    "declaredLines": list(table.declared_header_line_numbers),
                    "inferredLines": list(table.inferred_header_line_numbers),
                },
            }
        return None

    def _ranked_ranges(self, query, doc, cap):
        engine = self.library.get_engine(doc)
        if self.catalogued and (doc is None or doc in self.catalogued):
            if doc not in self.range_readers:
                entries = (
                    self.library.catalog if doc is None else [r for r in self.library.catalog if r["document"] == doc]
                )
                self.range_readers[doc] = RankedRangeReader(engine, entries)
            packet = self.range_readers[doc].packet(query, self.corpus, cap)
            if packet["sources"]:
                return {**self._view(packet), "readingStrategy": "ranked_ranges"}
        return {**self._view(engine.packet(query, "flat", cap)), "readingStrategy": "passage_fallback"}

    def _current(self, doc, revision):
        if doc not in self.engine.digests:
            raise ValueError("Unknown library document")
        if self.engine.digests[doc] != revision:
            raise ValueError("Stale document revision")
        try:
            with (self.corpus / doc).open("rb") as handle:
                current = hashlib.file_digest(handle, "sha256").hexdigest()
        except FileNotFoundError as exc:
            raise ValueError("The document was removed; rebuild the snapshot") from exc
        if current != revision:
            raise ValueError("The document changed; rebuild the snapshot")
        return {"document": doc, "revision": current}

    def _view(self, packet):
        docs = {s["document"]: s["source_sha256"] for s in packet["sources"]}
        result = {
            "evidence": packet["text"],
            "evidenceTokens": packet["tokens"],
            "documents": [self._current(d, r) for d, r in docs.items()],
        }

        handles = self.table_citations.available(packet["sources"])
        if handles:
            result["tableCitations"] = handles
        return result

    def call(self, name, args):
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - set(props) or not set(required) <= set(args):
            raise ValueError("Invalid tool arguments")
        for k, x in args.items():
            spec = props[k]
            if spec["type"] == "string" and (
                not isinstance(x, str) or not x.strip() or len(x) > spec.get("maxLength", 4096)
            ):
                raise ValueError(f"Invalid {k}")
            if spec["type"] == "integer" and (
                type(x) is not int or not spec["minimum"] <= x <= spec.get("maximum", 2**31 - 1)
            ):
                raise ValueError(f"Invalid {k}")
        cap = args.get("max_tokens", 900)
        doc = args.get("document")
        if name == "open_table_citation":
            return self._view(self.table_citations.open(args["citation"]))
        if name == "search_table_rows":
            if doc not in self.table_readers:
                raise ValueError("This file has no recognized leading table. Use search_library.")
            result = self._compact_table(args["query"], doc, cap)
            if result is None:
                raise ValueError("The headers and a data row exceed this allowance. Increase max_tokens.")
            return result
        if name == "search_library":
            q = args["query"]
            if self.adaptive is not None:
                v = self.adaptive.packet(q, cap, doc)
            else:
                scope = self.library.resolver.resolve(q)
                selected = doc or scope.document
                if self.link_gate is not None:
                    original = args.get("original_query", q)
                    original_scope = self.library.resolver.resolve(original)
                    if original_scope.document and selected and original_scope.document != selected:
                        raise ValueError("The follow-up conflicts with the original document scope")
                    selected = selected or original_scope.document
                if selected is not None and selected not in self.engine.digests:
                    raise ValueError("Unknown library document")
                if self.link_gate is not None:
                    query = q if doc is not None and doc != scope.document else scope.query
                    if (
                        selected in self.table_readers
                        and not self.table_readers[selected].has_trailing_prose
                        and cap <= 160
                    ):
                        table = self._compact_table(query, selected, cap)
                        if table is not None:
                            return table
                    if selected is None and self.link_gate.applies(original):
                        v = self.link_readers[None].packet(query, "linked", cap)
                        return {**self._view(v), "readingStrategy": "linked"}
                    v = self.library.get_engine(selected).packet(query, "nearby", cap)
                    return {**self._view(v), "readingStrategy": "nearby"}
                if self.strategy == "ranked_ranges":
                    return self._ranked_ranges(scope.query, selected, cap)
                if self.strategy in {"named", "linked"}:
                    if selected not in self.link_readers:
                        self.link_readers[selected] = Links(self.library.get_engine(selected))
                    query = q if doc is not None and doc != scope.document else scope.query
                    v = self.link_readers[selected].packet(query, self.strategy, cap)
                elif (
                    self.strategy == "bundle" and self.catalogued and (selected is None or selected in self.catalogued)
                ):
                    v = self.library.get_bundle(selected).retrieve(scope.query, "bundle", cap)
                elif self.strategy in RAW_ARMS:
                    if selected not in self.raw_readers:
                        self.raw_readers[selected] = RawReader(self.library.get_engine(selected))
                    v = self.raw_readers[selected].packet(scope.query, self.strategy, cap)
                elif self.strategy == "compact":
                    v = CompactReader(self.library.get_engine(selected)).packet(scope.query, cap)
                else:
                    arm = "structure" if self.strategy == "bundle" else self.strategy
                    v = self.library.get_engine(selected).packet(scope.query, arm, cap)
            return self._view(v)
        self._current(doc, args["revision"])
        if name == "list_sections":
            all_sections = self.engine.outline(doc)
            offset = args.get("offset", 0)
            return {
                "sections": all_sections[offset : offset + 12],
                "nextOffset": offset + 12 if offset + 12 < len(all_sections) else None,
            }
        return self._view(self.engine.open_section(doc, args["section"], args["revision"], cap, args.get("start_line")))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument(
        "--strategy",
        choices=[
            "flat",
            "nearby",
            *RAW_ARMS,
            "structure",
            "compact",
            "adaptive",
            "bundle",
            "ranked_ranges",
            "named",
            "linked",
            "linked_when_named",
            "source_context",
        ],
        default="structure",
    )
    cli.add_argument("--catalogue", type=Path, help="Directory containing the source-bound precomputed catalogue")
    cli.add_argument("--cache", type=Path)
    a = cli.parse_args()
    corpus = a.corpus.resolve()
    if any(p.is_symlink() for p in corpus.rglob("*")):
        raise ValueError("The local snapshot must contain ordinary files")
    if (a.catalogue is not None) != (a.strategy in {"bundle", "ranked_ranges"}):
        cli.error("--catalogue is required for the bundle and ranked_ranges strategies")
    records = []
    if a.catalogue is not None:
        validate(corpus, a.catalogue)
        records = json.loads((a.catalogue / "records.json").read_bytes())
    with DenseEncoder(a.cache) as encoder:
        if a.strategy == "adaptive":
            adaptive = LibraryReader(corpus, encoder, {})
            library = adaptive.library
        else:
            adaptive = None
            titles = {}
            for f in corpus.rglob("*"):
                if f.is_file() and f.suffix.lower() in {".md", ".markdown", ".txt"}:
                    with f.open(encoding="utf-8-sig") as source:
                        title = next((clean(m[2]) for s in source if (m := HEADING.match(s)) and len(m[1]) == 1), "")
                    if title:
                        titles[f.relative_to(corpus).as_posix()] = {"title": title}
            library = ScopedLibrary(corpus, encoder, titles, records)
        with ExitStack() as cleanup:
            cleanup.callback((adaptive or library).close)
            server = RetrievalServer(library, corpus, a.strategy, adaptive)
            cleanup.callback(server.close)
            serve(server)


if __name__ == "__main__":
    main()
