"""Alternate the two actual compact stdio readers on equal, warm query workloads."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from demo.library_transfer.compact_usability import product as native

from .html_mixed_replay import MixedClient


class CountingPipe:
    def __init__(self, stream):
        self.stream = stream
        self.bytes = 0

    def write(self, s):
        self.bytes += len(s.encode("utf-8"))
        return self.stream.write(s)

    def readline(self):
        s = self.stream.readline()
        self.bytes += len(s.encode("utf-8"))
        return s

    def flush(self):
        self.stream.flush()

    def close(self):
        self.stream.close()


def client(stack, root, cache, mode):
    obj = MixedClient(root, cache, full_tools=False)
    if mode == "production":
        obj.command[2] = "demo.library_transfer.linked_tables.html_production"
    stack.enter_context(obj)
    obj.proc.stdin = CountingPipe(obj.proc.stdin)
    obj.proc.stdout = CountingPipe(obj.proc.stdout)
    return obj


def measure(variants, args, order):
    pair = {}
    expected = None
    for build in order:
        rpc = variants[build]
        prev = rpc.proc.stdin.bytes, rpc.proc.stdout.bytes
        started = perf_counter()
        data = rpc.call("search_library", **args)
        duration = (perf_counter() - started) * 1000
        # Compact references are deliberately private to each session. They have a fixed width.
        openings = [{k: v for k, v in o.items() if k != "ref"} for o in data["openings"]]
        values = data["route"], data["originals"], openings, rpc.last_display.split("\n\nOpen\n", 1)[0]
        if expected is not None:
            assert expected == values
        expected = values
        pair[build] = dict(
            ms=duration,
            requestBytes=rpc.proc.stdin.bytes - prev[0],
            replyBytes=rpc.proc.stdout.bytes - prev[1],
            visibleBytes=len(rpc.last_display.encode()),
            visibleTokens=rpc.receipts[-1]["sdkText"],
        )
    return pair


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--linked", type=Path, required=True)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    qs = native.study.read(native.OUT / "selection.json")["rows"]
    examples = native.study.read(native.OUT.parent / "html-original-mixed-replay.json")["examples"]
    public = [(q["id"], q["question"], q["original"]) for q in qs]
    panels = (
        ("public", native.OUT / "originals", [*public, *((k, q, None) for k, q, _ in public)], 440),
        ("linked", args.linked, [(k, q["query"], None) for k, q in examples.items()], 900),
    )
    out = dict(
        method="Three timed rounds after a warm-up round per public input. Matched alternating true compact "
        "stdio calls on two resident readers. Includes serialization, UTF-8 transport and client decoding. "
        "Both readers use the same populated local embedding cache and original library scope.",
        rows=[],
    )
    for panel, root, questions, budget in panels:
        with ExitStack() as stack:
            variants = {mode: client(stack, root, args.cache, mode) for mode in ("production", "frozen")}
            for rep in range(4):
                for j, (qid, question, doc) in enumerate(questions):
                    for k, mode in enumerate(("guarded", "passage", "nearby")):
                        options = dict(query=question, max_tokens=budget, mode=mode)
                        if doc:
                            options["document"] = doc
                        order = tuple(variants) if (rep + j + k) % 2 else tuple(reversed(variants))
                        pair = measure(variants, options, order)
                        if rep:
                            out["rows"].append(
                                dict(panel=panel, repeat=rep, id=qid, doc=doc, mode=mode, first=order[0], **pair)
                            )
        results = [r for r in out["rows"] if r["panel"] == panel]
        out[panel] = {
            build: dict(
                n=len(results),
                p50Ms=median(x[build]["ms"] for x in results),
                meanReplyBytes=mean(x[build]["replyBytes"] for x in results),
                meanRequestBytes=mean(x[build]["requestBytes"] for x in results),
                meanDisplayBytes=mean(x[build]["visibleBytes"] for x in results),
                meanDisplayTokens=mean(x[build]["visibleTokens"] for x in results),
            )
            for build in ("frozen", "production")
        }
        print(panel, out[panel], flush=True)
    with args.output.open("x") as f:
        json.dump(out, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
