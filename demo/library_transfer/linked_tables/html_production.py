"""Serve original files locally with only the ranking indexes used by this MCP surface."""

import argparse
import json
import tempfile
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from itertools import islice
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.capabilities.native_service import project
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import Hybrid
from fli_demo.section_mcp import serve

from .html_compact import CompactMixed
from .html_ingest import HTMLLibrary
from .html_mixed import MixedServer, install_html
from .html_search import HTMLSearch
from .html_service import HTMLServer


class PassageIndex(Engine):
    """Reuse the reference reader's source segmentation, passage scores and evidence packer."""

    def __init__(self, corpus, encoder):
        self.corpus = corpus
        self.encoder = encoder
        self.atoms = []
        self.flat = []
        self.units = []
        self.lines = {}
        self.digests = {}
        self.sections = {}
        self.by_doc = {}
        self.titles = {}
        self.dependencies = {}
        for path in sorted(corpus.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".md", ".txt", ".markdown"}:
                self._ingest(path)
        if not self.atoms:
            raise ValueError("No source text in corpus")
        self.flat_index = Hybrid([self.label(w.doc) + "\n" + w.text for w in self.flat], encoder)

    def packet(self, question, arm="flat", budget=900, document=None):
        if arm not in {"flat", "nearby"}:
            raise ValueError("This server enables passage and nearby ranking")
        return super().packet(question, arm, budget, document)

    def close(self):
        self.flat_index.db.close()


class OriginalHTMLUnits:
    """Resolve native blocks and report unavailable links without scoring them."""

    def __init__(self, library):
        self.library = library
        self.links = {edge.id: edge for edge in library.links}
        self.outgoing = defaultdict(list)
        for edge in library.links:
            self.outgoing[edge.source_id].append(edge)
        self.endpoint_docs = frozenset()

    def close(self):
        pass


def can_rank_link(library, positions):
    kinds = {"heading", "prose", "row", "headerRow", "caption", "link"}
    searchable = {key for key in positions if library.units[key].kind in kinds}
    candidates = {}
    for edge in library.links:
        if edge.status != "resolved" or edge.source_id not in searchable:
            continue
        # File-wide links can share thousands of destination blocks. Two distinct
        # candidates suffice to establish that one of them differs from the origin.
        group = id(edge.target_ids)
        if group not in candidates:
            candidates[group] = tuple(islice((key for key in edge.target_ids if key in searchable), 2))
        if any(key != edge.source_id for key in candidates[group]):
            return True
    return False


def allowed_files(root, allowed):
    if allowed is None:
        chosen = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    else:
        chosen = set(allowed)
    for name in chosen:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != name or not (root / path).is_file():
            raise ValueError("Allowed file must identify an existing relative file inside the library")
        path = root / path
        if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
            raise ValueError("Allowed files must be ordinary local source files")
    return chosen


@contextmanager
def production_server(originals, encoder, allowed=None):
    root = Path(originals).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a local original-files directory")
    files = allowed_files(root, allowed)
    ordinary = {f for f in files if Path(f).suffix.lower() not in {".html", ".htm"}}
    with tempfile.TemporaryDirectory(prefix="library-production-") as temp, ExitStack() as cleanup:
        corpus = Path(temp)
        metadata, _ = project(root, corpus, files=ordinary)
        html = HTMLLibrary(root, files=files - ordinary)
        positions = install_html(html, corpus, metadata)
        if not metadata:
            raise ValueError("No searchable authorized files")
        idx = PassageIndex(corpus, encoder)
        cleanup.callback(idx.close)
        library = SimpleNamespace(global_index=idx, encoder=encoder, catalog=())
        # An empty position map suppresses the experimental server's eager endpoint index.
        server = MixedServer(library, corpus, root, metadata, html, {})
        cleanup.callback(server.close)
        if positions:
            server.positions = positions
            if can_rank_link(html, positions):
                other = [idx.label(w.doc) + "\n" + w.text for w in idx.flat if metadata[w.doc]["kind"] != "html"]
                source_index = HTMLSearch(html, encoder, extra_endpoints=other, build_passages=False)
            else:
                source_index = OriginalHTMLUnits(html)
            server.html = HTMLServer(source_index)
            for tool in ("open_source", "follow_link"):
                server.tools[tool] = server.html.tools[tool]
        yield server


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--originals", required=True, type=Path)
    cli.add_argument("--cache", type=Path)
    cli.add_argument("--allow-file", action="append", help="Authorize only these exact library-relative files")
    cli.add_argument("--full-tools", action="store_true")
    cli.add_argument("--query", help="Run one detailed JSON search instead of serving stdio MCP")
    cli.add_argument("--document")
    cli.add_argument("--mode", choices=("guarded", "passage", "nearby"), default="guarded")
    cli.add_argument("--max-tokens", type=int, default=900)
    args = cli.parse_args()
    with DenseEncoder(args.cache) as encoder, production_server(args.originals, encoder, args.allow_file) as server:
        if args.query is None:
            serve(server if args.full_tools else CompactMixed(server))
        else:
            options = dict(query=args.query, mode=args.mode, max_tokens=args.max_tokens)
            if args.document is not None:
                options["document"] = args.document
            print(json.dumps(server.call("search_library", options), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
