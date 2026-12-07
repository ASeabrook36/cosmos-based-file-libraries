import pytest

from demo.library_transfer.eval.compact_outcomes import validate_labels
from demo.library_transfer.reader import Engine
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.reader.test_reader import TestEncoder

from .engine import EvidenceExpansion, locator


@pytest.fixture
def seeded(tmp_path):
    doc = tmp_path / ("An unusually long but plausible name for a dated regional publication.md")
    doc.write_text(
        "# Station log\nNorth station.\nBackground.\nEast station.\nBackground.\n"
        "West station.\nBackground.\nSouth station.\n\nRainfall was seven.\n"
    )
    e = Engine(tmp_path, TestEncoder())
    ids = e.by_doc[doc.name]
    seed = e._pack([[ids[i]] for i in (1, 3, 5, 7)], 900)
    yield e, seed, ids
    e.close()


@pytest.mark.parametrize("method", ["expand", "expand_append"])
def test_recovers_additional_located_evidence_at_exact_seed_budget(seeded, method):
    e, base, ids = seeded
    cap = base["tokens"]
    view = getattr(EvidenceExpansion(e), method)(base, [[ids[-1]]], cap)
    assert view["addedSourceSlices"] == 1 and "Rainfall was seven." in view["text"]
    assert {locator(r) for r in base["sources"]} < {locator(r) for r in view["sources"]}
    assert view["tokens"] == tokens(view["text"]) <= cap
    validate_labels(view, e.lines)


def test_rejects_invisible_and_stale_original_sources(seeded):
    e, base, ids = seeded
    x = EvidenceExpansion(e)
    with pytest.raises(ValueError):
        x.expand({**base, "sources": [{**base["sources"][0], "source_sha256": "stale"}]}, [[ids[-1]]])
    with pytest.raises(ValueError):
        x.expand({**base, "sources": [e._source(ids[-1])]}, [[ids[-1]]])


def test_no_new_sources_preserves_all_original_locations(seeded):
    e, base, _ = seeded
    view = EvidenceExpansion(e).expand(base, [], base["tokens"])
    assert view["sources"] == base["sources"]
    assert view["tokens"] <= base["tokens"]
    validate_labels(view, e.lines)


def test_complete_physical_header_repaired_even_after_parser_splits_it(tmp_path):
    p = tmp_path / "report.md"
    cols = [f"District {i} monthly measurements" for i in range(44)]
    p.write_text("# Survey\n|" + "|".join(cols) + "|\n|" + "|".join("---" for _ in cols) + "|\n|7|11|\n")
    e = Engine(tmp_path, TestEncoder())
    try:
        from .pairs import table_rows

        x = EvidenceExpansion(e)
        row = next(iter(e.dependencies))
        header = e.dependencies[row]
        assert len(x.header_parts[header]) > 1
        seed = e._pack([[row, header]], 900)
        assert not table_rows(x, seed)[0]["entireHeaderVisible"]
        out = x.expand_append(seed, [], 900)
        assert table_rows(x, out)[0]["entireHeaderVisible"]
        validate_labels(out, e.lines)
    finally:
        e.close()


def test_no_new_evidence_returns_identical_original_prompt(seeded):
    e, base, _ = seeded
    out = EvidenceExpansion(e).expand_append(base, [], base["tokens"])
    assert out["text"] == base["text"] and out["sources"] == base["sources"]
