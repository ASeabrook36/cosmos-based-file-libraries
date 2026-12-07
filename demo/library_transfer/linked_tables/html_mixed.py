"""Search original Office, text and linked HTML together using one local read-only MCP server."""

import argparse
import json
import tempfile
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import perf_counter
from urllib.parse import quote

from demo.library_transfer.capabilities.native_service import OriginalServer, project
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.scoped.reader import ScopedLibrary
from fli_demo.section_mcp import serve

from .html_compact import CompactMixed
from .html_ingest import HTMLLibrary
from .html_search import HTMLSearch, compact
from .html_service import HTMLServer


def install_html(lib, corpus, metadata):
    """Give every rendered line an exact physical HTML unit and every cell its containing row."""
    positions = {}
    blocks = defaultdict(list)
    for u in lib.units.values():
        if u.text and u.kind in {"prose", "heading", "row", "headerRow", "caption", "link"}:
            blocks[u.document].append(u)
    for name, doc in lib.documents.items():
        view = quote(name, safe=".-_") + ".md"
        if view in metadata:
            raise ValueError("Conflicting original source names")
        ordered = sorted(blocks[name], key=lambda u: u.start_byte)
        if not ordered:
            continue
        parts = []
        for line, u in enumerate(ordered, 1):
            pos = (view, line)
            positions[u.id] = pos
            for cell in u.cells:
                positions[cell] = pos
            parts.append(
                dict(
                    start=line,
                    end=line,
                    location=dict(
                        htmlUnit=u.id, kind=u.kind, bytes=[u.start_byte, u.end_byte], lines=[u.start_line, u.end_line]
                    ),
                )
            )
        (corpus / view).write_text("\n".join(u.text for u in ordered) + "\n", encoding="utf-8")
        metadata[view] = dict(
            kind="html", file=name, sourceSHA256=doc.revision, lineCount=len(ordered), parts=parts, allowStructure=False
        )
    return positions


class MixedServer(OriginalServer):
    def __init__(self, lib, corpus, originals, metadata, html, positions):
        super().__init__(lib, corpus, originals, metadata)
        self.adapter = html
        self.positions = positions
        self.by_original = defaultdict(set)
        for source, meta in metadata.items():
            self.by_original[meta["file"]].add(source)
        self.at_line = defaultdict(list)
        for k, atom in enumerate(self.engine.atoms):
            self.at_line[atom.doc, atom.line].append(k)
        self.html = None
        if positions:
            other = [
                self.engine.label(u.doc) + "\n" + u.text for u in self.engine.flat if metadata[u.doc]["kind"] != "html"
            ]
            self.html = HTMLServer(HTMLSearch(html, lib.encoder, extra_endpoints=other, build_passages=False))
            for tool in ("open_source", "follow_link"):
                self.tools[tool] = self.html.tools[tool]
        desc, props, req = self.tools["search_library"]
        self.tools["search_library"] = (
            "Search the authorized original files together. Guarded search can join an HTML link "
            "whose independently relevant ends are in scope. Passage and nearby share that index.",
            {**props, "mode": {"type": "string", "enum": ["guarded", "passage", "nearby"]}},
            req,
        )

    def close(self):
        if self.html:
            self.html.index.close()
        super().close()

    def _current(self, doc, revision):
        if doc in self.metadata:
            path = self.originals / self.metadata[doc]["file"]
            if any(x.is_symlink() for x in (path, *path.parents) if x.is_relative_to(self.originals)):
                raise ValueError("Original became a symbolic link; rebuild the snapshot")
        return super()._current(doc, revision)

    def _view(self, packet):
        merged = []
        for src in packet["sources"]:
            if (
                merged
                and src["document"] == merged[-1]["document"]
                and merged[-1]["start_line"] <= src["start_line"] <= merged[-1]["end_line"] + 1
            ):
                merged[-1]["end_line"] = max(src["end_line"], merged[-1]["end_line"])
            else:
                merged.append(dict(src))
        result = super()._view({**packet, "sources": merged})
        for hit in result["hits"]:
            if self.metadata[hit["document"]]["kind"] != "html":
                continue
            units = [loc["location"]["htmlUnit"] for loc in hit["nativeLocations"]]
            hit["htmlUnits"] = list(dict.fromkeys(units))
        return result

    def _scope(self, document):
        if document is None:
            return set(self.metadata)
        if document in self.by_original:
            return self.by_original[document]
        if document in self.metadata:
            return {document}
        raise ValueError("Unknown or unauthorized original file")

    def _linked(self, query, vector, hot, views, cap):
        if not self.html or not hot.intersection(self.html.index.endpoint_docs):
            return None
        permitted = {self.metadata[x]["file"] for x in views}
        scores = self.html.index.parts.scores(query, vector)
        pair = self.html.index.pair(scores, hot, True, None, permitted)
        if not pair:
            return None
        edge, target = pair
        origin = self.adapter.units[edge.source_id]
        ids = [*((origin.caption_id,) if origin.caption_id else ()), *origin.headers, origin.id, target.id]
        if any(i not in self.positions for i in ids):
            return None
        groups = [self.at_line[key] for key in dict.fromkeys(self.positions[i] for i in ids)]
        if not all(groups):
            return None
        joined = self.engine._pack(groups, cap)
        if len(joined["sources"]) != len({k for keys in groups for k in keys}):
            return None
        return groups, dict(
            edge_id=edge.id,
            source_id=origin.id,
            target_id=target.id,
            href=edge.href,
            source_revision=origin.revision,
            target_revision=target.revision,
        )

    def call(self, name, args):
        if self.html and name in ("open_source", "follow_link"):
            return self.html.call(name, args)
        if name != "search_library":
            return super().call(name, args)
        if not isinstance(args, dict) or not {"query"} <= args.keys() <= self.tools[name][1].keys():
            raise ValueError("Invalid search arguments")
        q = args["query"]
        cap = args.get("max_tokens", 900)
        mode = args.get("mode", "guarded")
        if not isinstance(q, str) or not q.strip() or len(q) > 4000 or type(cap) is not int or not 48 <= cap <= 6000:
            raise ValueError("Invalid query or evidence allowance")
        if mode not in ("guarded", "passage", "nearby"):
            raise ValueError("Unknown retrieval mode")
        explicit = args.get("document")
        if explicit is not None and (not isinstance(explicit, str) or not explicit):
            raise ValueError("Invalid original file")
        views = self._scope(explicit)
        t = perf_counter()
        vec = self.library.encoder.encode([q], cache=False)[0]
        encoded = perf_counter()
        _, rank = self.engine._direct(q, vec)
        windows = [self.engine.flat[j] for j in rank if self.engine.flat[j].doc in views]
        hot = {self.metadata[w.doc]["file"] for w in windows[:3]}
        ranked = perf_counter()
        pair = self._linked(q, vec, hot, views, cap) if mode == "guarded" else None
        joined = perf_counter()
        groups, relation = pair if pair else ([], None)
        for w in windows:
            keys = w.keys
            if mode == "nearby":
                doc = self.engine.by_doc[w.doc]
                keys = range(max(doc[0], keys[0] - 2), min(doc[-1], keys[-1] + 2) + 1)
            groups.append(keys)
        packet = self.engine._pack(groups, cap)
        result = self._view(packet)
        result["route"] = "linked then passage" if relation else ("nearby" if mode == "nearby" else "passage")
        result["relation"] = relation
        result["timingMs"] = dict(
            encode=(encoded - t) * 1000,
            commonRank=(ranked - encoded) * 1000,
            candidateJoin=(joined - ranked) * 1000,
            packAndVerify=(perf_counter() - joined) * 1000,
        )
        result["payloadTokens"] = 0
        for _ in range(3):
            result["payloadTokens"] = tokens(compact(result))
        return result


@contextmanager
def mixed_server(originals, encoder, allowed_files=None):
    root = Path(originals).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a local original-files directory")
    if allowed_files is None:
        files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    else:
        files = set(allowed_files)
        for name in files:
            p = Path(name)
            if p.is_absolute() or ".." in p.parts or p.as_posix() != name or not (root / p).is_file():
                raise ValueError("Allowed file must identify an existing relative file inside the library")
    for name in files:
        p = root / name
        if any(s.is_symlink() for s in (p, *p.parents) if s.is_relative_to(root)):
            raise ValueError("Allowed files must be ordinary local source files")
    native = {f for f in files if Path(f).suffix.lower() not in {".html", ".htm"}}
    with tempfile.TemporaryDirectory(prefix="library-originals-") as tmp, ExitStack() as clean:
        corpus = Path(tmp)
        metadata, _ = project(root, corpus, files=native)
        html = HTMLLibrary(root, files=files - native)
        positions = install_html(html, corpus, metadata)
        if not metadata:
            raise ValueError("No searchable authorized files")
        lib = ScopedLibrary(corpus, encoder, {})
        clean.callback(lib.close)
        server = MixedServer(lib, corpus, root, metadata, html, positions)
        clean.callback(server.close)
        yield server


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--originals", type=Path, required=True)
    p.add_argument(
        "--allow-file", action="append", help="Limit this entire server to these original relative filenames"
    )
    p.add_argument("--cache", type=Path)
    p.add_argument("--query")
    p.add_argument(
        "--full-tools", action="store_true", help="Expose full original handles and detailed source metadata"
    )
    p.add_argument("--document")
    p.add_argument("--mode", choices=("guarded", "passage", "nearby"), default="guarded")
    p.add_argument("--max-tokens", type=int, default=900)
    a = p.parse_args()
    with DenseEncoder(a.cache) as encoder, mixed_server(a.originals, encoder, a.allow_file) as server:
        if a.query is None:
            serve(server if a.full_tools else CompactMixed(server))
        else:
            print(
                json.dumps(
                    server.call(
                        "search_library",
                        dict(
                            query=a.query,
                            mode=a.mode,
                            max_tokens=a.max_tokens,
                            **({"document": a.document} if a.document else {}),
                        ),
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
            )


if __name__ == "__main__":
    main()
