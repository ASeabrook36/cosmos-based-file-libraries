"""Search an original HTML directory locally or expose it using the read-only MCP stdio protocol."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder
from fli_demo.section_mcp import Server, serve

from .html_ingest import HTMLLibrary
from .html_search import HTMLSearch

STRING = {"type": "string"}
INTEGER = {"type": "integer", "minimum": 0}
MODES = ("guarded", "passage", "nearby", "linked", "parts")


class HTMLServer(Server):
    def __init__(self, index):
        self.index = index
        self.library = index.library
        self.initialized = False
        self.ready = False
        self.tools = {
            "search_html": (
                "Search local HTML. Default guarded search joins a source-declared link when both ends match; "
                "otherwise it returns ordinary passages. Cite document and native lines/bytes from evidence.",
                {
                    "query": STRING,
                    "mode": {"type": "string", "enum": list(MODES)},
                    "max_tokens": {"type": "integer", "minimum": 160, "maximum": 5500},
                    "document": STRING,
                },
                ["query"],
            ),
            "open_source": (
                "Reopen a revision-bound HTML citation by its id. Returns exact original markup, source "
                "coordinates, native header/caption handles and outgoing authored links. Continue long markup "
                "with raw_offset or more link choices with links_offset.",
                {"unit_id": STRING, "raw_offset": INTEGER, "links_offset": INTEGER},
                ["unit_id"],
            ),
            "follow_link": (
                "Open the cited source and one target block of a verified local href. Pass a target_id "
                "from search, or omit it to page through the available original destination blocks. "
                "Missing or ambiguous destinations have no selectable targets.",
                {"edge_id": STRING, "target_id": STRING, "offset": INTEGER},
                ["edge_id"],
            ),
        }

    def compact_source(self, source, offset=0):
        doc = self.library.documents[source["document"]]
        raw = source["raw_html"]
        if offset > len(raw):
            raise ValueError("Raw markup offset is outside this source block")
        end = min(len(raw), offset + 6000)
        start_byte = source["start_byte"] + len(raw[:offset].encode(doc.encoding))
        markup = raw[offset:end]
        return dict(
            id=source["id"],
            document=source["document"],
            revision=source["revision"],
            kind=source["kind"],
            bytes=[source["start_byte"], source["end_byte"]],
            lines=[source["start_line"], source["end_line"]],
            text=source["text"][:1800],
            full_visible_chars=len(source["text"]),
            raw_html=markup,
            raw_bytes=[start_byte, start_byte + len(markup.encode(doc.encoding))],
            next_raw_offset=end if end < len(raw) else None,
            headers=source["headers"],
            header_status=source["header_status"],
            caption_id=source["caption_id"],
        )

    @staticmethod
    def brief(edge):
        return dict(
            id=edge.id,
            source=edge.source_id,
            href=edge.href,
            status=edge.status,
            reason=edge.reason,
            target_document=edge.target_document,
            target_count=len(edge.target_ids),
        )

    def call(self, name, args):
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or not set(required) <= set(args) <= props.keys():
            raise ValueError("Invalid tool arguments")
        for k, v in args.items():
            if props[k]["type"] == "integer":
                if type(v) is not int or v < props[k].get("minimum", 0) or v > props[k].get("maximum", 2**60):
                    raise ValueError("Integer argument outside its bounds")
            elif not isinstance(v, str) or not v:
                raise ValueError("Expected nonempty string argument")
        if name == "search_html":
            return self.index.search(**args)
        if name == "open_source":
            unit = args["unit_id"]
            if unit not in self.library.units:
                raise ValueError("Unknown or stale original source handle")
            result = self.compact_source(self.library.open(unit), args.get("raw_offset", 0))
            edges = self.index.outgoing.get(unit, [])
            offset = args.get("links_offset", 0)
            if offset > len(edges):
                raise ValueError("Link offset is outside this source block")
            result["outgoing"] = [self.brief(e) for e in edges[offset : offset + 8]]
            result["next_links_offset"] = offset + 8 if offset + 8 < len(edges) else None
            return result
        edge = self.index.links.get(args["edge_id"])
        if not edge:
            raise ValueError("Unknown or stale original link handle")
        if "target_id" in args:
            if "offset" in args:
                raise ValueError("Use offset only when listing available targets")
            got = self.library.open_link(edge.id, args["target_id"])
            return dict(
                link=self.brief(edge),
                anchor={"html": got["anchor_html"], "bytes": [got["anchor_start_byte"], got["anchor_end_byte"]]},
                source=self.compact_source(got["source"]),
                cell=self.compact_source(got["cell"]) if got["cell"] else None,
                headers=[self.compact_source(v) for v in got["headers"]],
                caption=self.compact_source(got["caption"]) if got["caption"] else None,
                destination=got["destination"],
                target=self.compact_source(got["targets"][0]),
            )
        units = self.library.units
        origins = {units[edge.source_id].document}
        if edge.target_document:
            origins.add(edge.target_document)
        for doc in origins:
            self.library._current(self.library.documents[doc])
        offset = args.get("offset", 0)
        if offset > len(edge.target_ids):
            raise ValueError("Target offset outside available blocks")
        page = [
            dict(id=i, kind=units[i].kind, lines=[units[i].start_line, units[i].end_line], preview=units[i].text[:120])
            for i in edge.target_ids[offset : offset + 12]
        ]
        return dict(
            link=self.brief(edge), targets=page, next_offset=offset + 12 if offset + 12 < len(edge.target_ids) else None
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--query", help="Execute one local search and print its evidence instead of serving MCP")
    parser.add_argument("--mode", choices=MODES, default="guarded")
    parser.add_argument("--max-tokens", type=int, default=900)
    parser.add_argument("--document")
    args = parser.parse_args()
    lib = HTMLLibrary(args.originals)
    with DenseEncoder(args.cache) as enc:
        index = HTMLSearch(lib, enc)
        try:
            if args.query is None:
                serve(HTMLServer(index))
            else:
                print(
                    json.dumps(
                        index.search(args.query, args.mode, args.max_tokens, args.document),
                        indent=2,
                        ensure_ascii=False,
                    )
                )
        finally:
            index.close()


if __name__ == "__main__":
    main()
