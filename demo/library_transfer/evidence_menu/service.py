"""Local MCP search menu and one batch open of revision-checked original source ranges."""

import argparse
import hashlib
import json
from collections import OrderedDict
from pathlib import Path

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.reader import DenseEncoder, Engine
from fli_demo.section_mcp import Server, serve

from .reader import BUDGET, MAX_READS, MenuReader, batch_open, render_menu

TOOLS = {
    "search_options": (
        "Find candidate ranges with reading prices. Navigation previews are solely for selecting evidence.",
        {"query": {"type": "string", "minLength": 1, "maxLength": 4000}},
        ["query"],
    ),
    "open_ranges": (
        "Open up to six choices from one search menu in a single read. Only the resulting originals are citable.",
        {"menu": {"type": "string"}, "choices": {"type": "array", "items": {"type": "string"}}},
        ["menu", "choices"],
    ),
}


class MenuServer(Server):
    def __init__(self, reader, corpus, presentation):
        self.initialized = self.ready = False
        self.tools = TOOLS
        self.reader, self.corpus, self.presentation = reader, corpus, presentation
        self.menus = OrderedDict()
        self.opened = None

    def register(self, menu):
        key = hashlib.sha256(json.dumps(menu["options"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
        self.menus[key] = menu
        self.menus.move_to_end(key)
        if len(self.menus) > 32:
            self.menus.popitem(last=False)
        return key

    def call(self, name, args):
        if not isinstance(args, dict):
            raise ValueError("Invalid menu arguments")
        if name == "search_options" and set(args) == {"query"}:
            q = args["query"]
            if self.reader is None or not isinstance(q, str) or not q.strip() or len(q) > 4000:
                raise ValueError("Invalid source search")
            m = self.reader.menu(q)
            return {
                "menu": self.register(m),
                "budget": BUDGET,
                "maximumChoices": MAX_READS,
                "navigation": "Generated search descriptions, never evidence."
                if self.presentation == "description"
                else "Literal previews for navigation. Cite opened originals.",
                "options": render_menu(m, self.presentation),
            }
        if name != "open_ranges" or set(args) != {"menu", "choices"} or not isinstance(args["menu"], str):
            raise ValueError("Invalid source open")
        menu = self.menus.get(args["menu"])
        if menu is None:
            raise ValueError("Unknown or expired source menu")
        try:
            v = batch_open(menu, args["choices"], self.corpus)
        except OSError as exc:
            raise ValueError("The original file is unavailable") from exc
        self.opened = v
        return {
            "evidence": v["text"],
            "evidenceTokens": v["tokens"],
            "selected": v["selected"],
            "rejected": v["rejected"],
            "revisions": {s["document"]: s["source_sha256"] for s in v["sources"]},
        }


def dispatch(menu, choices, corpus):
    """Pass the model's one structured selection through the same MCP tools/call handler used by the demo."""
    server = MenuServer(None, corpus, "preview")
    server.ready = True
    args = {"menu": server.register(menu), "choices": choices}
    reply = server.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "open_ranges", "arguments": args}}
    )
    if "error" in reply or reply["result"]["isError"]:
        raise ValueError(f"Verified menu lookup failed: {reply}")
    assert reply["result"]["structuredContent"]["evidence"] == server.opened["text"]
    return server.opened


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--catalogue", type=Path, required=True)
    p.add_argument("--presentation", choices=("preview", "description"), default="description")
    p.add_argument("--cache", type=Path)
    a = p.parse_args()
    validate(a.corpus, a.catalogue)
    with DenseEncoder(a.cache) as enc:
        e = Engine(a.corpus, enc)
        try:
            r = MenuReader(e, json.loads((a.catalogue / "records.json").read_bytes()))
            try:
                serve(MenuServer(r, a.corpus, a.presentation))
            finally:
                r.close()
        finally:
            e.close()
