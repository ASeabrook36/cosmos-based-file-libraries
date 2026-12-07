import hashlib

import pytest

from demo.library_transfer.sparse_fields.field import Sources, SparseIndex
from demo.library_transfer.sparse_fields.serve import SparseReader


class LiteralTokenizer:
    def encode(self, _):
        return [9], [1.0]


def test_original_read_and_stale_source(tmp_path):
    source = tmp_path / "notes"
    source.mkdir()
    doc = source / "case.md"
    doc.write_text("# Warranty\n## Timing\nThe cooling fan is covered for five years.\n")
    binding = Sources(source)
    index = SparseIndex.encode([([9], [0.75])] * len(binding.flat))
    file = tmp_path / "weights.npz"
    index.write(file)
    index_hash = hashlib.sha256(file.read_bytes()).hexdigest()
    reader = SparseReader(
        source, file, {"documents": binding.digests}, {"fields": {"plain": {"sha256": index_hash}}}, LiteralTokenizer()
    )
    result = reader.packet("How long is the warranty?", "case.md")
    assert "five years" in result["text"]
    assert {s["source_sha256"] for s in result["sources"]} == {binding.digests["case.md"]}
    with pytest.raises(ValueError, match="Unknown source"):
        reader.packet("question", "other.md")
    doc.write_text("# Warranty\nCoverage changed.\n")
    with pytest.raises(ValueError, match="Source revision changed"):
        reader.packet("question", "case.md")
