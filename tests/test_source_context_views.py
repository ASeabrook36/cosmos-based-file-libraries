import copy
from pathlib import Path

import pytest

from fli_demo.nearby_control_mcp import ProximityLibrary, size
from fli_demo.source_context_mcp import ContextLibrary
from fli_demo.source_view import compact, expand


@pytest.fixture
def library(tmp_path):
    rows = [f"| Piece {n} | {n + 22} |" for n in range(200)]
    (tmp_path / "sample.v1.md").write_text(
        "# Printed title\n\n## Listed sizes\n\n| Piece | Width |\n| --- | --- |\n" + "\n".join(rows) + "\n"
    )
    return tmp_path


def test_compact_reconstructs_entire_search_reply_and_order(library):
    result = ContextLibrary(library, "context").search("Piece 175")
    assert len(result["sources"]) > 3
    small = compact(result)
    assert list(small["documents"]) == ["sample.v1.md"]
    assert small["sources"][0]["text"] == result["sources"][0]["text"]
    assert expand(small) == result
    assert expand(compact({"kind": "source_passages", "sources": []}))["sources"] == []


def test_compact_cannot_merge_distinct_revisions_or_lose_unrecognized_fields(library):
    result = ContextLibrary(library, "context").search("Piece 175")
    row = copy.deepcopy(result["sources"][0])
    row["reference"] = row["reference"].replace(row["source_sha256"], "0" * 64)
    row["source_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Conflicting"):
        compact({**result, "sources": [*result["sources"], row]})
    result["sources"][0]["units"] = "cm"
    with pytest.raises(ValueError, match="unrecognized"):
        compact(result)


def test_proximity_uses_unchanged_prefix_and_only_whole_original_lines(library: Path):
    ordinary = ContextLibrary(library, "plain").search("Piece 175")["sources"]
    structural = ContextLibrary(library, "context").search("Piece 175")["sources"]
    nearby = ProximityLibrary(library).search("Piece 175")["sources"]
    assert nearby[: len(ordinary)] == structural[: len(ordinary)] == ordinary
    assert 0 < size(nearby[len(ordinary) :]) <= size(structural[len(ordinary) :])
    for row in nearby[len(ordinary) :]:
        lines = (library / row["document"]).read_text().splitlines(keepends=True)
        assert "".join(lines[row["start_line"] - 1 : row["end_line"]]) == row["text"]
