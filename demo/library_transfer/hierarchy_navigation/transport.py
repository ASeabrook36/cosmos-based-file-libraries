"""Native MCP service for actual, cost-matched document-read selections."""

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from demo.library_transfer.hierarchy_navigation.ranges import Originals
from fli_demo.section_mcp import Server, serve

TOOLS = {
    "read_source": (
        "Open one option from the menu. Its displayed cost is charged to your remaining "
        "source allowance. You can make at most two successful reads.",
        {"option": {"type": "string"}},
        ["option"],
    )
}


class Proxy(Server):
    def __init__(self, args):
        self.ready = self.initialized = False
        self.tools = TOOLS
        self.args = args
        filename = args.ledger.parent.name
        suffix = "-" + args.arm
        if not filename.endswith(suffix):
            raise ValueError("Invalid query binding")
        self.q = filename[: -len(suffix)]
        manifest = json.loads(args.socket.read_bytes())
        self.bound = manifest["queries"][self.q]
        self.options = self.bound["arms"][args.arm]
        self.orig = Originals(Path(__file__).resolve().parents[3] / manifest["corpus"], manifest["documents"])
        self.cap = manifest["sourceCap"]

    def call(self, name, args):
        if name != "read_source" or not isinstance(args, dict) or set(args) != {"option"}:
            raise ValueError("Choose one advertised option ID")
        opt = args["option"]
        if type(opt) is not str or opt not in self.options:
            raise ValueError("Unknown option")
        prior = (
            [] if not self.args.ledger.exists() else [json.loads(s) for s in self.args.ledger.read_text().splitlines()]
        )
        if len(prior) >= 2 or any(row["args"] == args for row in prior):
            raise ValueError("This option was already opened or no reads remain")
        remaining = self.cap - self.bound["openingTokens"] - sum(r["packet"]["tokens"] for r in prior)
        spec = self.options[opt]
        if spec["cost"] > remaining:
            raise ValueError(f"The option costs {spec['cost']} tokens and {remaining} remain")
        v = self.orig.view(self.bound["document"], *spec["range"])
        if v["tokens"] != spec["cost"]:
            raise ValueError("Published price changed")
        packet = {
            **v,
            "option": opt,
            "kind": spec["kind"],
            "pairedKind": spec["sourceKind"],
            "sameSpan": spec["sameSpan"],
            "remaining": remaining - v["tokens"],
        }
        with self.args.ledger.open("a") as f:
            print(json.dumps({"tool": name, "args": args, "packet": packet}), file=f)
        return {"text": v["text"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("proxy",))
    p.add_argument("--arm", required=True, choices=("headings", "windows"))
    p.add_argument("--ledger", required=True, type=Path)
    p.add_argument("--socket", required=True, type=Path, help="Read-only frozen option manifest")
    serve(Proxy(p.parse_args()))
