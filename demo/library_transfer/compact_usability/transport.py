"""Forward actual product opens while enforcing the same experimental evidence and call allowances."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from fli_demo.section_mcp import Server, serve


class BoundServer(Server):
    def __init__(self, folder, arm, ledger):
        self.stack = ExitStack()
        self.arm = arm
        self.ledger = ledger
        self.events = ledger.with_suffix(".transport.jsonl")
        self.qid = ledger.parent.name.removesuffix("-" + arm)
        self.q = next(x for x in p.study.read(folder / "packets.json") if x["id"] == self.qid)
        self.bank = p.study.read(folder / "source-bank.json")[self.qid]
        schema = self.bank["detailedSchemas" if arm == "detailed" else "compactSchemas"]
        self.tools = {
            s["name"]: (s["description"], s["inputSchema"]["properties"], s["inputSchema"]["required"]) for s in schema
        }
        self.initialized = self.ready = False
        self.full = self.short = None
        self.spent = self.q["sourceTokens"]
        self.attempts = 0
        self.seen = set(o["ref"] for o in self.bank["actualCompactResponse"]["structuredContent"]["openings"])

    def start(self):
        if self.short:
            return
        enc = self.stack.enter_context(DenseEncoder(p.CACHE))
        self.full, self.short = self.stack.enter_context(p.active(self.q, enc))
        a, b = p.opening(self.q, self.full, self.short)
        assert a["structuredContent"]["evidence"] == self.q["canonicalOpening"]
        assert b["content"][0]["text"] == self.q["compact"]["text"]
        assert p.key("registry", self.short.refs) == p.key("registry", self.bank["compactControls"])

    def record(self, path, entry):
        with path.open("a") as f:
            print(p.compact(entry), file=f)

    def handle(self, msg):
        started = perf_counter()
        response = super().handle(msg)
        if not response:
            return None
        if msg["method"] == "initialize":
            response["result"]["instructions"] = (
                "Use an offered original-source read only if it would help. "
                "You have two attempts and up to 380 source tokens per read."
            )
        elif msg["method"] == "tools/call" and not response.get("result", {}).get("isError") and "result" in response:
            response["result"] = response["result"]["structuredContent"]
        result = response.get("result", {})
        self.record(
            self.events,
            dict(
                method=msg["method"],
                request=msg,
                response=response,
                ms=(perf_counter() - started) * 1000,
                requestWire=tokens(p.compact(msg) + "\n"),
                responseWire=tokens(p.compact(response) + "\n"),
                sdkText=sum(tokens(v["text"]) for v in result.get("content", []) if v["type"] == "text"),
            ),
        )
        return response

    def call(self, tool, args):
        self.attempts += 1
        if self.attempts > 2:
            raise ValueError("The two optional attempts have been used")
        self.start()
        if not isinstance(args, dict):
            raise ValueError("Invalid source arguments")
        options = dict(args)
        maximum = options.pop("max_tokens", p.READ)
        if type(maximum) is not int or maximum < 48:
            raise ValueError("A source read needs an allowance of at least 48 tokens")
        room = min(maximum, p.READ, p.TOTAL - self.spent)
        if self.arm == "compact":
            ref = options.get("ref")
            if set(options) != {"ref"} or ref not in self.seen:
                raise ValueError("Choose a displayed reference")
            method, native_args = self.short.refs[ref]
            native_args = dict(native_args)
        else:
            lookup = {p.key(method, par): ref for ref, (method, par) in self.short.refs.items()}
            ref = lookup.get(p.key(tool, options))
            if ref is None:
                raise ValueError("Choose an original operation at the advertised position and revision")
            method, native_args = tool, options
        if method == "more":
            result = p.request(self.short, "open_result", dict(ref=ref))
            text = ""
            cost = 0
            for o in result["structuredContent"].get("openings", []):
                if o["kind"] == "linked pair":
                    text += o["location"] + "\n"
                    cost += tokens(o["location"])
            original = None
        else:
            if method == "open_evidence":
                if room < 48:
                    raise ValueError("Insufficient source allowance")
                native_args = {**native_args, "max_tokens": room}
            original = p.request(self.full, method, native_args)
            data = original["structuredContent"]
            text, cost = p.canonical(method, data)
            if cost > room or data.get("budgetNeeded"):
                raise ValueError("This opening exceeds the remaining per-read source allowance")
            short_args = dict(ref=ref, **({"max_tokens": room} if method == "open_evidence" else {}))
            # Render the very same already-verified original result through the product's compact presenter.
            with patch.object(self.full, "call", return_value=data):
                concise = p.request(self.short, "open_result", short_args)
            result = concise if self.arm == "compact" else original
        if cost > room:
            raise ValueError("This opening exceeds the remaining source allowance")
        self.spent += cost
        available = (result if method == "more" else concise)["structuredContent"].get("openings", [])
        self.seen.update(x["ref"] for x in available)
        entry = dict(
            tool=tool,
            args=args,
            ref=ref,
            method=method,
            nativeArgs=native_args,
            canonical=text,
            sourceTokens=cost,
            spent=self.spent,
            visibleText=result["content"][0]["text"],
            resultSHA=p.study.qc.digest(p.compact(result).encode()),
            originalSHA=None if not original else p.study.qc.digest(p.compact(original["structuredContent"]).encode()),
        )
        self.record(self.ledger, entry)
        return result


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["proxy"])
    cli.add_argument("--arm", choices=("compact", "detailed"), required=True)
    cli.add_argument("--socket", type=Path, required=True)
    cli.add_argument("--ledger", type=Path, required=True)
    args = cli.parse_args()
    server = BoundServer(args.socket, args.arm, args.ledger)
    try:
        serve(server)
    finally:
        server.stack.close()


if __name__ == "__main__":
    main()
