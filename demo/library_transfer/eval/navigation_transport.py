"""Serve matched, document-bound navigation tools and verify the source costs advertised by each menu."""

import json
import socket
import socketserver

import interactive_tools
from navigation import ARMS, CAP, ITEM, MENU, OPEN, NavigationFile

from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import Resolver

TOOLS = {
    "search_passages": (
        "Re-search within the selected file. Returns original evidence and new read options.",
        {"query": {"type": "string"}},
        ["query"],
    ),
    "read_source": (
        "Open one to three advertised option IDs together. Each item costs at most 280 source tokens.",
        {"ids": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string"}}},
        ["ids"],
    ),
}


def resolver(corpus):
    titles = {}
    for p in sorted(corpus.glob("*.md")):
        with p.open() as f:
            titles[p.name] = f.readline().strip().removeprefix("# ")
    return Resolver(titles, {d: {"title": t} for d, t in titles.items()})


def prepare(corpus, neutral, cache):
    route = resolver(corpus)
    packets, bindings = [], {}
    with DenseEncoder(cache) as enc:
        for q in neutral:
            assert set(q) == {"id", "question"}
            scope = route.resolve(q["question"])
            assert scope.document
            file = NavigationFile(corpus, scope.document, enc)
            try:
                offerings = file.offer(scope.query)
                standard, sections = offerings.values()
                assert (
                    standard["opening"] == sections["opening"]
                    and standard["ids"] == sections["ids"]
                    and standard["ids"]
                )
                for arm, v in offerings.items():
                    assert v["openingTokens"] <= OPEN and v["menuTokens"] <= MENU and v["tokens"] <= CAP
                    for line, idx in zip(v["menu"].splitlines(), v["ids"], strict=True):
                        card = file.open([idx], arm, set(v["ids"]))
                        assert f"open {card['tokens']} tokens" in line and card["tokens"] <= ITEM
                    # Timings are operational measurements, excluded from the semantic packet hash.
                    v.pop("retrievalMs")
                packets.append({**q, "document": scope.document, **offerings})
                bindings[q["id"]] = {"document": scope.document, "ids": standard["ids"]}
                print(q["id"], len(file.heads), "source headings", len(standard["ids"]), "matched options", flush=True)
            finally:
                file.close()
    return packets, bindings


def broker(args):
    bindings = json.loads(args.extra.read_bytes())
    enc = DenseEncoder(cache_path=args.cache)
    files = {doc: NavigationFile(args.corpus, doc, enc) for doc in sorted({q["document"] for q in bindings.values()})}

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                r = json.loads(self.rfile.readline(30000))
                bound = bindings[r["id"]]
                file = files[bound["document"]]
                if r["arm"] not in ARMS:
                    raise ValueError("Unknown arm")
                if r["tool"] == "search_passages":
                    q = r["args"]["query"].strip()
                    if not q:
                        raise ValueError("Empty query")
                    packet = file.offer(q)[r["arm"]]
                elif r["tool"] == "read_source":
                    allowed = set(bound["ids"]) | set(r["offered"])
                    packet = file.open(r["args"]["ids"], r["arm"], allowed)
                else:
                    raise ValueError("Unknown tool")
                result = {"packet": packet}
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                result = {"error": str(exc)}
            self.wfile.write((json.dumps(result) + "\n").encode())

    try:
        with socketserver.UnixStreamServer(str(args.socket), Handler) as srv:
            srv.serve_forever()
    finally:
        for f in files.values():
            f.close()
        enc.close()


class Proxy(interactive_tools.Proxy):
    def __init__(self, args):
        super().__init__(args)
        self.tools = TOOLS
        self.offered = set()
        self.qid = args.ledger.parent.name.removesuffix("-" + args.arm)

    def call(self, name, args):
        if self.count >= 2:
            raise ValueError("Two successful follow-up calls have been used.")
        _, props, required = self.tools[name]
        if not isinstance(args, dict) or set(args) - props.keys() or not set(required) <= args.keys():
            raise ValueError("Invalid arguments")
        req = dict(tool=name, args=args, arm=self.args.arm, id=self.qid, offered=sorted(self.offered))
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(self.args.socket))
            s.sendall((json.dumps(req) + "\n").encode())
            result = json.loads(s.makefile("rb").readline())
        if "error" in result:
            raise ValueError(result["error"])
        packet = result["packet"]
        if name == "search_passages":
            self.offered.update(packet["ids"])
        self.count += 1
        with self.args.ledger.open("a") as f:
            print(json.dumps(dict(tool=name, args=args, packet=packet)), file=f)
        return {"text": packet["text"]}
