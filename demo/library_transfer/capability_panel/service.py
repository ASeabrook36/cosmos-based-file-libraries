"""Price the same original reads for three menus and serve them through one actual MCP method."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fli_demo.section_mcp import Server, serve

ARMS = ("static", "exhaustive", "verified")
SUPPLEMENT = ("filewide", "regionwide")
KINDS = ("nearby", "section", "table")
READ_CAP = 480
TOTAL = 1200
DESCRIPTION = (
    "read_source(hit,kind) opens one original. nearby reads surrounding lines, section reads inside the "
    "source's heading boundary, and table reads the anchored data row with its printed column headers. "
    "Each read costs up to 480 source tokens. An operation requires that structure at its hit."
)
TOOLS = {
    "read_source": (
        "Read original source for a hit. Choose a kind. You have two attempts in total.",
        {"hit": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)}},
        ["hit", "kind"],
    )
}


def menu(arm, bank, file_kinds=None):
    if arm == "static":
        return DESCRIPTION
    rows = [DESCRIPTION]
    for hit, options in bank.items():
        if arm == "verified":
            values = [f"{kind} {v['packet']['tokens']} tokens" for kind, v in options.items()]
        else:
            kinds = KINDS
            if arm == "filewide":
                kinds = file_kinds[hit]
            elif arm == "regionwide":
                kinds = [k for k in KINDS if k in options]
            values = [f"{kind} up to {READ_CAP} tokens" for kind in kinds]
        rows.append(hit + " · " + " | ".join(values))
    return "\n".join(rows)


class Proxy(Server):
    def __init__(self, args):
        self.tools = TOOLS
        self.initialized = self.ready = False
        self.ledger = args.ledger
        self.attempt_path = self.ledger.with_suffix(".attempts.jsonl")
        self.attempts = []
        self.opened = []
        manifest = json.loads(args.socket.read_bytes())
        suffix = "-" + args.arm
        if args.arm not in (*ARMS, *SUPPLEMENT) or not args.ledger.parent.name.endswith(suffix):
            raise ValueError("Unknown session")
        self.q = manifest["queries"][args.ledger.parent.name[: -len(suffix)]]
        self.corpus = Path(__file__).resolve().parents[3] / manifest["corpus"]
        self.lines = {}

    def call(self, name, args):
        self.attempts.append(args)
        with self.attempt_path.open("a") as f:
            print(json.dumps(args), file=f)
        if len(self.attempts) > 2:
            raise ValueError("The two read attempts have been used")
        if name != "read_source" or not isinstance(args, dict) or set(args) != {"hit", "kind"}:
            raise ValueError("Choose a displayed hit and a reading kind")
        hit, kind = args["hit"], args["kind"]
        if not isinstance(hit, str) or kind not in KINDS or hit not in self.q["hits"]:
            raise ValueError("Unknown hit or reading kind")
        if args in self.attempts[:-1]:
            raise ValueError("That reading has already been attempted")
        spec = self.q["hits"][hit].get(kind)
        if spec is None:
            raise ValueError("This reading is unavailable at the requested hit")
        packet = spec["packet"]
        if self.q["openingTokens"] + sum(self.opened) + packet["tokens"] > TOTAL:
            raise ValueError("Insufficient remaining source tokens")
        for src in packet["sources"]:
            name = src["document"]
            if name not in self.lines:
                data = (self.corpus / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != src["source_sha256"]:
                    raise ValueError("Original source revision changed")
                self.lines[name] = data.decode().splitlines()
            lines = self.lines[name][src["start_line"] - 1 : src["end_line"]]
            end = src["end_char"]
            lines[-1] = lines[-1][:end]
            if "\n".join(lines) != src["text"] or src["text"] not in packet["text"]:
                raise ValueError("Original citation cannot be reopened")
        self.opened.append(packet["tokens"])
        with self.ledger.open("a") as f:
            print(
                json.dumps({"tool": "read_source", "args": args, "packet": {**packet, "hit": hit, "kind": kind}}),
                file=f,
            )
        return {"text": packet["text"]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["proxy"])
    cli.add_argument("--arm", choices=(*ARMS, *SUPPLEMENT), required=True)
    cli.add_argument("--socket", type=Path, required=True)
    cli.add_argument("--ledger", type=Path, required=True)
    serve(Proxy(cli.parse_args()))
