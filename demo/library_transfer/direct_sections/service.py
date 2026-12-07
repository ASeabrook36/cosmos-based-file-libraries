"""Serve the source-context reader and add explicit full-text search over a selected file's authored sections."""

import argparse
from contextlib import ExitStack
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import HEADING, clean
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.service import BUDGET, INT, QUERY, STRING, RetrievalServer
from fli_demo.section_mcp import serve

from .index import SectionIndex

SEARCH = "search_section_text"
OPEN = "open_section_text"


class SectionServer(RetrievalServer):
    def __init__(self, library, corpus, *, publisher_paths=False):
        super().__init__(library, corpus, "source_context")
        self.section_indexes = {}
        try:
            for doc, revision in self.engine.digests.items():
                raw = (corpus / doc).read_bytes()
                if not raw.decode("utf-8-sig").strip():
                    continue
                index = SectionIndex(doc, raw, library.encoder, publisher_paths=publisher_paths)
                self.section_indexes[doc] = index
                if index.revision != revision:
                    raise ValueError("Snapshot changed during indexing")
        except BaseException:
            self.close()
            raise
        self.tools = {
            **self.tools,
            SEARCH: (
                "Search the full text of original sections and their enclosing chapters in a selected file. "
                "Returns cited evidence, whole-section cost and a handle. Use search_library to locate a file.",
                {"document": STRING, "query": QUERY, "max_tokens": BUDGET},
                ["document", "query"],
            ),
            OPEN: (
                "Read the original section in source order. Use nextCursor to continue in the same revision.",
                {"document": STRING, "revision": STRING, "section_id": STRING, "max_tokens": BUDGET, "cursor": INT},
                ["document", "revision", "section_id"],
            ),
        }

    def close(self):
        for index in self.section_indexes.values():
            index.close()
        self.section_indexes.clear()
        super().close()

    def call(self, name, args):
        if name not in (SEARCH, OPEN):
            return super().call(name, args)
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid tool arguments")
        for key, val in args.items():
            spec = props[key]
            if spec["type"] == "string" and (
                not isinstance(val, str) or not val.strip() or len(val) > spec.get("maxLength", 4096)
            ):
                raise ValueError("Invalid " + key)
            if spec["type"] == "integer" and (
                type(val) is not int or not spec["minimum"] <= val <= spec.get("maximum", 2**31 - 1)
            ):
                raise ValueError("Invalid " + key)
        index = self.section_indexes.get(args["document"])
        if not index:
            raise ValueError("Unknown or empty library document")
        self._current(index.document, args.get("revision", index.revision))
        cap = args.get("max_tokens", 900)
        if name == SEARCH:
            return index.search(args["query"], cap)
        return index.open(args["section_id"], cap, args.get("cursor", 0))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--cache", type=Path)
    cli.add_argument(
        "--qasper-paths",
        action="store_true",
        help="Read explicit publisher heading paths in the QASPER Markdown export.",
    )
    args = cli.parse_args()
    corpus = args.corpus.resolve()
    if not corpus.is_dir() or any(p.is_symlink() for p in corpus.rglob("*")):
        raise ValueError("Expected an ordinary source directory")
    titles = {}
    for f in corpus.rglob("*"):
        if f.is_file() and f.suffix.lower() in {".md", ".markdown", ".txt"}:
            with f.open(encoding="utf-8-sig") as source:
                title = next((clean(m[2]) for line in source if (m := HEADING.match(line)) and len(m[1]) == 1), "")
            if title:
                titles[f.relative_to(corpus).as_posix()] = {"title": title}
    with DenseEncoder(args.cache) as encoder, ExitStack() as cleanup:
        library = ScopedLibrary(corpus, encoder, titles)
        cleanup.callback(library.close)
        server = SectionServer(library, corpus, publisher_paths=args.qasper_paths)
        cleanup.callback(server.close)
        serve(server)


if __name__ == "__main__":
    main()
