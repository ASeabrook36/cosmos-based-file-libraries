"""Read an extracted mixed library over MCP with reading choices attached to each actual search hit."""

import argparse
from contextlib import ExitStack
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.service import BUDGET, QUERY, STRING, RetrievalServer
from fli_demo.section_mcp import serve

from .manifest import SourceMap

OPEN = "open_evidence"


class CapabilityServer(RetrievalServer):
    def __init__(self, library, corpus):
        super().__init__(library, corpus, "flat")
        self.maps = {}
        for doc, revision in self.engine.digests.items():
            self._current(doc, revision)
            self.maps[doc] = SourceMap(doc, (corpus / doc).read_text(encoding="utf-8-sig"), revision=revision)
            self._current(doc, revision)
        self.tools = {
            "search_library": (
                "Find original passages and their available reading choices. Each hit has its own source revision.",
                {"query": QUERY, "document": STRING, "max_tokens": BUDGET},
                ["query"],
            ),
            OPEN: (
                "Open original text around an anchor, its containing section, or a table row with its headers. "
                "Use the source handle, revision and anchorLine from a search hit.",
                {
                    "document": STRING,
                    "revision": STRING,
                    "handle": STRING,
                    "anchor_line": {"type": "integer", "minimum": 1},
                    "max_tokens": BUDGET,
                },
                ["document", "revision", "handle", "anchor_line"],
            ),
        }

    def _view(self, packet):
        docs = {s["document"]: s["source_sha256"] for s in packet["sources"]}
        for doc, revision in docs.items():
            self._current(doc, revision)
        hits = []
        for s in packet["sources"]:
            doc = s["document"]
            hits.append(
                dict(
                    document=doc,
                    startLine=s["start_line"],
                    endLine=s["end_line"],
                    offers=self.maps[doc].offers(s["start_line"], s["end_line"]),
                )
            )
        return dict(evidence=packet["text"], evidenceTokens=packet["tokens"], revisions=docs, hits=hits)

    def call(self, name, args):
        if name != OPEN:
            return super().call(name, args)
        _, props, required = self.tools[OPEN]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid open arguments")
        if any(not isinstance(args[k], str) or not args[k] for k in ("document", "revision", "handle")):
            raise ValueError("Missing original source address")
        if type(args["anchor_line"]) is not int:
            raise ValueError("Expected integer anchor line")
        self._current(args["document"], args["revision"])
        opened = self.maps[args["document"]].open(args["handle"], args["anchor_line"], args.get("max_tokens", 900))
        return {k: v for k, v in opened.items() if k not in ("text", "tokens", "sources")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    root = args.corpus.resolve()
    if not root.is_dir() or any(p.is_symlink() for p in root.rglob("*")):
        raise ValueError("Expected an ordinary extracted library directory")
    with DenseEncoder(args.cache) as enc, ExitStack() as cleanup:
        lib = ScopedLibrary(root, enc, {})
        cleanup.callback(lib.close)
        server = CapabilityServer(lib, root)
        cleanup.callback(server.close)
        serve(server)


if __name__ == "__main__":
    main()
