"""Regression tests for source fidelity, scope, query-independent aliases and bounded access."""

import hashlib

import numpy as np
import pytest

from .engine import Engine, tokens


class TestEncoder:
    """Small deterministic test double. Production always verifies and runs the MiniLM weights."""

    def encode(self, texts, cache=True):
        data = np.zeros((len(texts), 24), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.casefold().split():
                data[i, hashlib.sha256(w.encode()).digest()[0] % data.shape[1]] += 1
        return data / np.maximum(1, np.linalg.norm(data, axis=1, keepdims=True))


@pytest.fixture
def library(tmp_path):
    (tmp_path / "west.md").write_text("# Comet manual\n\n## Release window\n\nUse the teal certificate.\n")
    (tmp_path / "east").mkdir()
    (tmp_path / "east/guide.md").write_text(
        "# Glass repairs\n\n## Shipping\n\nWeights by region.\n\n"
        "| Route | 2033 kg | 2034 kg |\n| --- | --- | --- |\n"
        "| Cedar | 42 | 63 |\n| Mint | 68 | 31 |\n"
    )
    e = Engine(
        tmp_path,
        TestEncoder(),
        extra_records=[
            {"document": "west.md", "start_line": 5, "end_line": 5, "text": "LOST-COMPASS release authority"},
        ],
    )
    yield e
    e.close()


@pytest.mark.parametrize("arm", ["flat", "nearby", "structure", "aliases"])
def test_visible_sources_match_original_offsets_and_cap(library, arm):
    p = library.packet("LOST-COMPASS weights by region Cedar 2034", arm, budget=110)
    assert 0 < p["tokens"] == tokens(p["text"]) <= 110
    assert "LOST-COMPASS" not in p["text"]
    for s in p["sources"]:
        assert s["text"] == library.lines[s["document"]][s["start_line"] - 1][s["start_char"] : s["end_char"]]
        assert s["text"] in p["text"]
        assert s["source_sha256"] == library.digests[s["document"]]


def test_lookup_exposes_citable_header_and_retains_source_revision(library):
    p = library.packet("Cedar weights and route", document="east/guide.md")
    assert "2034 kg" in p["text"] and "| Cedar | 42 | 63 |" in p["text"]
    assert all(s["document"] == "east/guide.md" for s in p["sources"])
    o = library.outline("west.md")[-1]
    assert o["path"][-1] == "Release window"
    v = library.open_section(o["document"], o["section"], o["revision"])
    assert "teal certificate" in v["text"]
    with pytest.raises(ValueError):
        library.open_section(o["document"], o["section"], "old")
    with pytest.raises(ValueError):
        library.packet("scope", document="../east/guide.md")


def test_large_and_repeated_lines_have_addressable_exact_slices(tmp_path):
    body = "Élève 青 brush twelve. " * 210
    (tmp_path / "record.md").write_text("# Draft\n" + body + "\n" + body)
    e = Engine(tmp_path, TestEncoder())
    try:
        assert len(e.atoms) > 6
        for arm in ("flat", "nearby", "structure"):
            p = e.packet("brush twelve", arm, 135)
            assert p["sources"] and p["tokens"] <= 135
            for s in p["sources"]:
                line = e.lines["record.md"][s["start_line"] - 1]
                assert line[s["start_char"] : s["end_char"]] == s["text"]
    finally:
        e.close()
