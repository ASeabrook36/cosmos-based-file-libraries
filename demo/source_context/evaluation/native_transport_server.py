"""Serve matched native source packets in three alternative MCP result field layouts."""

import argparse
import hashlib
from pathlib import Path

from fli_demo.section_mcp import Server, encoded, serve
from fli_demo.table_lookup_mcp import FamilyLibrary, FamilyServer

ROOT = Path(__file__).resolve().parents[3]
CORPUS = ROOT / "demo/source_context/libraries/zip-collisions/corpus"
MODES = ("dual", "text", "structured")
TOOL = "read_packet"
DESCRIPTION = "Read the local source packet and its delivery proof."
FIXTURES = {
    "small": (
        "family",
        "FY2026 ZIP January lodging amount 87574",
        "98d5c81e5a3779cfd27cbe8b6d1a37ecd759bf8466b983d1cdc367a029a0c050",
    ),
    "medium": (
        "row_first",
        "FY2026 entry Pittsburgh ZIP 15003 February lodging amount",
        "3c70b1b52679bfe61603a4a8d560e1ce5bdaa830756a5164588cbf8f43b3cb66",
    ),
    "large": (
        "family_typed",
        "ZIP 93618 October lodging dollar amount FY2026 FY2027 without county condition",
        "f8709929b2b4a89e16e14900489945a15de439d691f774d8ced3569325d2532f",
    ),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_packet(size):
    arm, query, expected = FIXTURES[size]
    typed = arm == "family_typed"
    server = FamilyServer(FamilyLibrary(CORPUS, "family" if typed else arm), typed)
    data = server.call("search_passages", {"query": query})
    raw = encoded(data).encode()
    if digest(raw) != expected:
        raise ValueError("The original source packet changed")
    return data


def tagged_packet(original, repeat):
    raw = encoded(original).encode()
    proof = "P-" + digest(b"native-transport-proof-v1\x00" + raw + str(repeat).encode())[:32]
    return {**original, "deliveryProof": proof}


def wire_result(data, mode):
    result = {"content": []}
    if mode in {"dual", "text"}:
        result["content"] = [{"type": "text", "text": encoded(data)}]
    if mode in {"dual", "structured"}:
        result["structuredContent"] = data
    result["isError"] = False
    return result


class ProbeServer(Server):
    def __init__(self, original, repeat, mode, sink):
        self.initialized = self.ready = False
        self.tools = {TOOL: (DESCRIPTION, {}, [])}
        self.data = tagged_packet(original, repeat)
        self.mode = mode
        self.sink = sink
        self.sent = False

    def call(self, name, args):
        if name != TOOL or args != {} or self.sent:
            raise ValueError("A packet can be read once with an empty argument object")
        self.sent = True
        return self.data

    def handle(self, message):
        reply = super().handle(message)
        if reply and isinstance(message, dict) and message.get("method") == "tools/call":
            if "structuredContent" in reply.get("result", {}):
                reply["result"] = wire_result(self.data, self.mode)
            # The common stdio server prints this exact encoded line with one LF.
            with self.sink.open("ab") as out:
                out.write((encoded(reply) + "\n").encode())
        return reply


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--size", choices=FIXTURES, required=True)
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--repeat", type=int, choices=(1, 2), required=True)
    p.add_argument("--wire", type=Path, required=True)
    a = p.parse_args()
    serve(ProbeServer(source_packet(a.size), a.repeat, a.mode, a.wire))
