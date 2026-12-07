import pytest

from .manifest import SourceMap


def test_one_report_offers_different_reads_at_different_source_locations():
    text = (
        "# Annual report\n## Discussion\nDemand fell in the east.\n## Sales\n"
        "| Region | 2025 |\n| --- | --- |\n| East | 61 |\n| West | 79 |"
    )
    doc = SourceMap("report.md", text)
    assert {r["kind"] for r in doc.offers(3, 3)} == {"section", "nearby"}
    choices = {r["kind"]: r for r in doc.offers(7, 7)}
    row = doc.open(choices["table"]["handle"], 7, 160)
    assert row["ranges"] == [(5, 5), (7, 7)] and row["tokens"] <= 160
    assert "2025" in row["evidence"] and "East" in row["evidence"] and "West" not in row["evidence"]
    assert all(source["source_sha256"] == doc.revision for source in row["sources"])
    with pytest.raises(ValueError):
        SourceMap("report.md", text + "\nNew text").open(choices["table"]["handle"], 7, 160)


def test_prose_with_example_markup_offers_only_nearby():
    doc = SourceMap("help.md", "# How markdown works\n```md\n## Ignored\n| X | Y |\n| --- | --- |\n| A | B |\n```\nEnd")
    assert [r["kind"] for r in doc.offers(6, 6)] == ["nearby"]
    long = SourceMap("prose.txt", "word " * 2000)
    hit = long.offers(1, 1)[0]
    result = long.open(hit["handle"], 1, 48)
    assert 0 < result["tokens"] <= 48 and result["sources"][0]["text"] == long.lines[0][: result["endChar"]]


def test_a_too_large_row_keeps_the_header_and_row_atomic():
    doc = SourceMap("long.md", "| Description | Price |\n| --- | --- |\n| " + "long " * 300 + "| 7 |")
    ref = next(r for r in doc.offers(3, 3) if r["kind"] == "table")
    ans = doc.open(ref["handle"], 3, 48)
    assert ans["budgetNeeded"] > 48 and not ans["sources"]
