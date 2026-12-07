"""Serve two read-only evidence tools over one already ingested local library."""

import argparse
import json
import socket
import socketserver
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from fli_demo.section_mcp import Server, serve  # noqa: E402

TOOLS = {
    "search_passages": (
        "Search original source with a new query. Optionally restrict to one exact document filename.",
        {"query": {"type": "string"}, "document": {"type": "string"}},
        ["query"],
    ),
    "read_source": (
        "Read a window from an original document. Give its exact filename and a physical source line.",
        {"document": {"type": "string"}, "line": {"type": "integer", "minimum": 1}},
        ["document", "line"],
    ),
}


def handle(engine, request, cap):
    arm, tool, args = request["arm"], request["tool"], request["args"]
    if tool == "search_passages":
        return engine.packet(args["query"], arm, cap, document=args.get("document") or None)
    if tool != "read_source":
        raise ValueError("Unknown tool")
    doc, line = args["document"], args["line"]
    if doc not in engine.by_doc or type(line) is not int or not 1 <= line <= len(engine.lines[doc]):
        raise ValueError("Unknown document or out-of-range line")
    started = perf_counter()
    keys = engine.by_doc[doc]
    anchor = min(range(len(keys)), key=lambda i: abs(engine.atoms[keys[i]].line - line))
    half = max(1, cap // 2)
    before = engine._pack([list(reversed(keys[:anchor]))], half)["sources"]
    first = anchor - len(before)
    # The second pass restores source order; reserve at least half the space for the requested line and its successors.
    window = engine._pack([keys[first : anchor + 1], keys[anchor + 1 :]], cap)
    return {**window, "retrievalMs": (perf_counter() - started) * 1000}


def broker(args):
    from demo.library_transfer.reader import DenseEncoder, Engine

    encoder = DenseEncoder(cache_path=args.cache)
    extra = json.loads(args.extra.read_text()) if args.extra else []
    engine = Engine(args.corpus, encoder, extra_records=extra)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                req = json.loads(self.rfile.readline(30000))
                result = {"packet": handle(engine, req, args.cap)}
            except (ValueError, TypeError, KeyError) as error:
                result = {"error": str(error)}
            self.wfile.write((json.dumps(result) + "\n").encode())

    try:
        with socketserver.UnixStreamServer(str(args.socket), Handler) as service:
            service.serve_forever()
    finally:
        engine.close()
        encoder.close()


class Proxy(Server):
    def __init__(self, args):
        self.ready = self.initialized = False
        self.tools = TOOLS
        self.args = args
        self.count = 0

    def call(self, name, args):
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid arguments")
        if self.count >= 2:
            raise ValueError("Two successful follow-ups have already been used. Answer from the returned evidence.")
        request = dict(tool=name, arm=self.args.arm, args=args)
        with socket.socket(socket.AF_UNIX) as stream:
            stream.connect(str(self.args.socket))
            stream.sendall((json.dumps(request) + "\n").encode())
            result = json.loads(stream.makefile("rb").readline())
        if "error" in result:
            raise ValueError(result["error"])
        packet = result["packet"]
        self.count += 1
        with self.args.ledger.open("a") as ledger:
            print(json.dumps(dict(tool=name, args=args, packet=packet)), file=ledger)
        return {"text": packet["text"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("broker", "proxy"))
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--cap", type=int, default=900)
    parser.add_argument("--corpus", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--arm")
    args = parser.parse_args()
    if args.mode == "broker":
        broker(args)
    else:
        serve(Proxy(args))


if __name__ == "__main__":
    main()
