import pytest

from fli_demo.citation_context import CitationContext


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "ledger.md").write_text(
        "# Parcel ledger\nVersion: Winter 2031\n\n## Desk receipts\n\n"
        "| Tag | Gross (kg) |\n| --- | --- |\n| Elm | 0.92 |\n"
        "\n| Tag | Net (g) |\n| --- | --- |\n| Elm | 819 |\n"
    )
    ctx = CitationContext(tmp_path)
    rows = [ctx.owners["ledger.md", n].evidence(n, n) for n in (1, 2, 4, 6, 8, 10, 12)]
    return ctx, rows


def test_each_original_row_resolves_to_its_own_column_label_and_visible_edition(lib):
    ctx, rows = lib
    result = ctx.resolve("The two values are 0.92 [ledger.md:L8] and 819 [ledger.md:L12].", rows)
    a, b = (result["sourceLinks"][k] for k in ("ledger.md:L8", "ledger.md:L12"))
    assert [s["source"]["start_line"] for s in a] == [6, 2, 4, 1]
    assert [s["source"]["start_line"] for s in b] == [10, 2, 4, 1]
    assert result["answer"].startswith("The two values are 0.92 [ledger.md:L8, ledger.md:L6-L6")


def test_undelivered_header_never_becomes_an_answer_reference(lib):
    ctx, rows = lib
    row = next(r for r in rows if r["start_line"] == 8)
    assert ctx.resolve("0.92 [ledger.md:L8].", [row]) == {"answer": "0.92 [ledger.md:L8].", "sourceLinks": {}}
    assert not ctx.resolve("0.92 [ledger.md:L7-L8].", rows)["sourceLinks"]


def test_conflicting_revision_and_fabricated_source_fail(lib):
    ctx, rows = lib
    for change in ({"source_sha256": "bad"}, {"heading_path": ["elsewhere"]}, {"text": "| Elm | 4 |"}):
        with pytest.raises(ValueError, match="stale"):
            ctx.resolve("0.92 [ledger.md:L8]", [{**rows[0], **change}])


def test_only_pure_reference_groups_are_rendered_and_supplied_refs_not_repeated(lib):
    ctx, rows = lib
    assert ctx.resolve("See [a ledger.md:L8 example].", rows)["sourceLinks"] == {}
    r = ctx.resolve("Mass [ledger.md:L8, ledger.md:L6].", rows)
    assert "ledger.md:L6-L6" not in r["answer"]
