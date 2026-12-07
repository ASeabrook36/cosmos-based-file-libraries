"""An identical-evidence MCP presentation that sends each revision and authored path once."""

from __future__ import annotations

import re

from .section_mcp import Server

CITATION = re.compile(r"(.+):L([1-9]\d*)-L([1-9]\d*)")
FIELDS = {"document", "source_sha256", "reference", "heading_path", "start_line", "end_line", "citation", "text"}


def compact(packet: dict) -> dict:
    """Keep the ranked order, original text and citations. Factor out repeated source handles."""
    if set(packet) != {"kind", "sources"} or packet["kind"] != "source_passages":
        raise ValueError("Expected a source passage packet")
    documents = {}
    sources = []
    for row in packet["sources"]:
        if set(row) != FIELDS:
            raise ValueError("Cannot compact an unrecognized source record")
        name, revision = row["document"], row["source_sha256"]
        prefix = f"{name}@{revision}#"
        if not row["reference"].startswith(prefix) or not re.fullmatch(r"[0-9a-f]{64}", revision):
            raise ValueError("Source handle does not match the document revision")
        node = row["reference"][len(prefix) :]
        document = documents.setdefault(name, {"sha256": revision, "sections": {}})
        path = document["sections"].setdefault(node, row["heading_path"])
        first, last = row["start_line"], row["end_line"]
        if document["sha256"] != revision or path != row["heading_path"] or not node:
            raise ValueError("Conflicting source revisions or headings")
        if first < 1 or last < first or row["citation"] != f"{name}:L{first}-L{last}":
            raise ValueError("Citation does not identify its source range")
        sources.append({"citation": row["citation"], "section": node, "text": row["text"]})
    return {"kind": "source_passages", "documents": documents, "sources": sources}


def expand(packet: dict) -> dict:
    """Reconstruct every field of each original record for citation checks or rich clients."""
    if set(packet) != {"kind", "documents", "sources"} or packet["kind"] != "source_passages":
        raise ValueError("Expected a compact source passage packet")
    sources = []
    for row in packet["sources"]:
        ref = CITATION.fullmatch(row["citation"])
        if not ref or int(ref[2]) > int(ref[3]):
            raise ValueError("Invalid compact passage citation")
        name, node = ref[1], row["section"]
        doc = packet["documents"][name]
        sources.append(
            {
                "document": name,
                "source_sha256": doc["sha256"],
                "heading_path": doc["sections"][node],
                "reference": f"{name}@{doc['sha256']}#{node}",
                "start_line": int(ref[2]),
                "end_line": int(ref[3]),
                "citation": row["citation"],
                "text": row["text"],
            }
        )
    return {"kind": packet["kind"], "sources": sources}


class CompactServer(Server):
    def call(self, name: str, args: dict) -> dict:
        return compact(super().call(name, args))
