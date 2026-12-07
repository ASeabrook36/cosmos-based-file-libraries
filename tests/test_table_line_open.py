from copy import deepcopy

import pytest

from fli_demo.table_line_open import TableLineOpener


@pytest.fixture
def fixture(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    src = corpus / "rates.md"
    src.write_text(
        "# Rates\n\n| Class | Rate (USD) |\n| --- | --- |\n| A | 7 |\n| B | 14 |\n\n"
        "| Class | Rate (CAD) |\n| --- | --- |\n| A | 30 |\n\n"
        "| Rate | Rate |\n| --- | --- |\n| A | 50 |\n"
    )
    reader = TableLineOpener(corpus, "my-library")
    delivered = [reader.context.owners[src.name, 1].evidence(1, 14)]
    return src, reader, delivered


def test_open_uses_original_span_and_governing_header(fixture):
    src, reader, delivered = fixture
    answer = "A and B cost 7 and 14 USD [rates.md:L5–L6]. A costs 30 CAD (rates.md, line 10)."
    result = reader.bind(answer, delivered)
    assert result["answer"] == answer
    for link, first, header in zip(result["links"], (5, 10), (3, 8), strict=True):
        assert answer[link["start"] : link["end"]] == link["reference"]
        opened = TableLineOpener(src.parent, "my-library").open(link["target"])
        assert opened["row"]["start_line"] == first and opened["header"]["start_line"] == header
        assert opened["row"]["source_sha256"] == opened["header"]["source_sha256"]


def test_rejects_unsupported_coordinates_and_undelivered_material(fixture):
    _, reader, delivered = fixture
    answer = "rates.md:L5-L10 rates.md:L999 rates.md:L14 rates.md:L3 rates.md:L4 ../rates.md:L6"
    assert not reader.bind(answer, delivered)["links"]
    row = reader.context.owners["rates.md", 5].evidence(5, 5)
    assert not reader.bind("rates.md:L5", [row])["links"]
    assert not reader.bind("rates.md:L5-L6", [row])["links"]
    stale = deepcopy(delivered)
    stale[0]["text"] = "Changed"
    with pytest.raises(ValueError, match="stale"):
        reader.bind("rates.md:L5", stale)


def test_rejects_wrong_namespace_changed_source_and_forged_header(fixture):
    src, reader, delivered = fixture
    t = reader.bind("rates.md:L5", delivered)["links"][0]["target"]
    for invalid in [dict(t, library="different"), dict(t, header=8), dict(t, last=True)]:
        with pytest.raises(ValueError):
            reader.open(invalid)
    (src.parent / "other.md").write_text("# Other\n")
    assert TableLineOpener(src.parent, "my-library").open(t)["row"]["start_line"] == 5
    src.write_text(src.read_text().replace("7 |", "9 |"))
    with pytest.raises(ValueError):
        TableLineOpener(src.parent, "my-library").open(t)


def test_known_native_projection_requires_native_coordinate_opener(fixture):
    src, _, delivered = fixture
    provenance = src.parent.parent / "provenance"
    provenance.mkdir(exist_ok=True)
    (provenance / (src.name + ".grid.json")).write_text("{}")
    assert not TableLineOpener(src.parent, "my-library").bind("rates.md:L5", delivered)["links"]
