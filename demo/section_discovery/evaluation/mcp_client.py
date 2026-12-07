"""Minimal local MCP client for the frozen evaluation. JSON-RPC over stdio."""

import json
import selectors
import subprocess
import sys
from pathlib import Path

from quota_cli import clean_env, encode


class LibraryClient:
    def __init__(self, corpus, arm, descriptions):
        args = [sys.executable, "-m", "fli_demo.section_mcp", "--corpus", str(corpus), "--arm", arm]
        if arm == "descriptions":
            args += ["--descriptions", str(descriptions)]
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=clean_env(),
            text=True,
            cwd=Path(__file__).resolve().parents[3],
            bufsize=1,
        )
        self.sequence = 0
        try:
            initial = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fli-discovery-evaluation", "version": "1"},
                },
            )
            if initial["protocolVersion"] != "2025-06-18":
                raise RuntimeError("MCP protocol version mismatch")
            self.send({"method": "notifications/initialized"})
            self.tools = self.request("tools/list", {})["tools"]
        except Exception:
            self.close()
            raise

    def send(self, payload):
        self.proc.stdin.write(encode({"jsonrpc": "2.0", **payload}) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params):
        self.sequence += 1
        self.send({"id": self.sequence, "method": method, "params": params})
        with selectors.DefaultSelector() as selector:
            selector.register(self.proc.stdout, selectors.EVENT_READ)
            if not selector.select(60):
                raise TimeoutError(f"Local MCP server timed out on {method}")
        raw = self.proc.stdout.readline()
        if not raw:
            raise RuntimeError(f"Local MCP server exited on {method}")
        response = json.loads(raw)
        if response.get("id") != self.sequence or "error" in response:
            raise RuntimeError(f"MCP {method} failed: {response.get('error')}")
        return response["result"]

    def call(self, tool, arguments):
        reply = self.request("tools/call", {"name": tool, "arguments": arguments})
        if reply.get("isError"):
            return {"error": reply["content"][0]["text"]}
        result = json.loads(reply["content"][0]["text"])
        if "structuredContent" in reply and result != reply["structuredContent"]:
            raise RuntimeError("MCP structured result differs from its text view")
        return result

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdout.close()
