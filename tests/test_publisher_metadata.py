import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from fli_demo.publisher_metadata import declared_edition
from fli_demo.publisher_metadata_mcp import library
from fli_demo.section_mcp import encoded
from fli_demo.source_context import MAX_EXTRA_BYTES, MAX_EXTRA_RANGES, MAX_EXTRA_TEXT_BYTES


def test_independently_authored_shuffled_field_shapes():
    fixture = Path(__file__).resolve().parents[1] / "demo/source_context/publisher_metadata/fixtures.json"
    cases = json.loads(fixture.read_bytes())
    assert len(cases) == 24 and sum(r["expectedLine"] > 0 for r in cases) == 12
    for r in cases:
        actual = declared_edition(r["document"].splitlines(keepends=True))
        expected = (r["expectedLine"], r["expectedValue"])
        assert ((actual.line, actual.value) if actual else (0, "")) == expected, r["kind"]


def test_semantic_scope_boundaries_and_nonexecuting_parse():
    examples = [
        "# File\n<dcterms:hasVersion>Related book</dcterms:hasVersion>\n",
        "# File\n<!-- begin\n<version>8</version>\nend -->\n",
        "# File\n<script>\n<version>8</version>\n</script>\n",
        "# File\n<version>8</version>\n<version>9\nBody.",
        "# File\nVersion: 7\n" + ("\n" * 65) + "Version: 8\n",
        "---\ntitle: Archive\nexamples:\n  version: 8\n---\n# Fields\n",
        "---\nversion: &v Eight\ncopy: *v\n---\n# Book\n",
        "---\nversion: !!str Eight\n---\n# Book\n",
        "+++\n[tool]\nversion='nested'\n+++\n# Book\n",
        "+++\nversion='One'\nversion='Two'\n+++\n# Book\n",
        "# Fisheries\n\n## Form example\nEdition: 8\n",
        "# Mechanical controls\n<version>Revision: 8\n",
        "# One\n<meta name='version' name='effective' content='7'>\n",
        "# Record\nPublisher date: July 2026\n",
        "# Record\n## X\n\nEdition: June 2025\n",
        "# Record\n    Version: 7\n",
        "# Record\nVersion: 8\nRevision: 9\n",
    ]
    random.Random(5482).shuffle(examples)
    for text in examples:
        assert declared_edition(text.splitlines(keepends=True)) is None, text


def test_configured_key_labels_exact_bytes_and_xml_syntax():
    examples = [
        ("\ufeff# Gläser\r\n\r\n<imprint>Imprint: Sommer 2025\r\n\r\n## Body\r\n", 3),
        ('<?xml version="1.0" encoding="UTF-8"?>\n<metadata>\n<imprint>Sommer 2025</imprint>\n</metadata>\n', 3),
        (
            "<!DOCTYPE html>\n<html lang='de'>\n<head>\n<title>Gläser</title>\n"
            "<meta content='Sommer 2025' name='imprint'/>\n</head>\n",
            5,
        ),
        ("---\nother: 2\nimprint: 'Sommer 2025'\n---\n# Gläser\n", 3),
        ("+++\nimprint='Sommer 2025'\n+++\n# Gläser\n", 2),
    ]
    for text, n in examples:
        lines = text.splitlines(keepends=True)
        got = declared_edition(lines, {"imprint"})
        assert got and (got.line, got.value) == (n, "Sommer 2025")
        assert "Sommer 2025" in lines[n - 1]
        assert declared_edition(lines) is None
    with pytest.raises(ValueError):
        declared_edition([], {"bad key"})


def test_automatic_attachment_is_revision_bound_scoped_and_preserves_prefix(tmp_path):
    originals = {}
    kinds = [("<version>Version: January 1, 2025", "new.md"), ("Edition: August 1, 2023", "old.md")]
    for field, name in kinds:
        data = (
            "# Atlas handbook\r\n\r\n"
            + field
            + "\r\n\r\n## Claims\r\n\r\n"
            + "\r\n".join(f"An entry on page {n} tracks unused documents." for n in range(50))
            + "\r\n\r\nUse the amber seal when dispatching a lost ledger.\r\n"
        ).encode()
        (tmp_path / name).write_bytes(data)
        originals[name] = data
    ops = {a: library(tmp_path, a) for a in ("plain", "context", "governing_context", "publisher_context")}
    q = "Which edition applies to dispatching a lost ledger with the amber seal?"
    packet, why = ops["publisher_context"].packet(q)
    base = ops["plain"].search(q)["sources"]
    assert packet["sources"][: len(base)] == base
    assert any(r["relation"] == "publisher_declared_edition" for s in why for r in s["selection"])
    extras = packet["sources"][len(base) :]
    assert len(extras) <= MAX_EXTRA_RANGES and sum(len(encoded(r).encode()) + 1 for r in extras) <= MAX_EXTRA_BYTES
    assert sum(len(r["text"].encode()) for r in extras) <= MAX_EXTRA_TEXT_BYTES
    seen = set()
    for r in packet["sources"]:
        raw = originals[r["document"]]
        assert r["source_sha256"] == hashlib.sha256(raw).hexdigest()
        assert r["text"].encode() == b"".join(raw.splitlines(keepends=True)[r["start_line"] - 1 : r["end_line"]])
        seen.update((r["document"], n) for n in range(r["start_line"], r["end_line"] + 1))
    for doc in {r["document"] for r in base}:
        assert (doc, 3) in seen
    # Prompt-free executable MCP entry point and identical model-facing schema.
    req = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "audit", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    lists = []
    for arm in ("plain", "publisher_context"):
        p = subprocess.run(
            [sys.executable, "-m", "fli_demo.publisher_metadata_mcp", "--corpus", str(tmp_path), "--arm", arm],
            input="".join(json.dumps(x) + "\n" for x in req),
            text=True,
            capture_output=True,
            check=True,
        )
        lists.append(json.loads(p.stdout.splitlines()[-1]))
    assert lists[0] == lists[1] and lists[0]["result"]["tools"][0]["name"] == "search_passages"
    for lib in ops.values():
        lib.db.close()
