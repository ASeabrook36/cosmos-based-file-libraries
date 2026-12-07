import pytest

from fli_demo.cell_citation_lookup import FolderCellCitationServer, issued_cell_spans, one_cell_citation

ID = "cell-a1234567890bcdef"
CITE = "[" + ID + "]"
SECOND = "cell-1234567890abcdef"
ISSUED = {CITE: {"cell": ["B8", "3"]}, "[" + SECOND + "]": {"cell": ["B9", "5"]}}


@pytest.mark.parametrize(
    "reference",
    [
        ID,
        CITE,
        f"【{ID}】",
        f"({ID})",
        f"‘{ID}’",
        f"`{CITE}`",
        f"［test.xlsx.md:L9；{ID}］",
        f"[old.xlsx.md:L3-L4; L7; {ID}]",
        f"〔test.xlsx.md:L8、{ID}〕",
    ],
)
def test_one_exact_id_with_punctuation(reference):
    assert one_cell_citation(reference, ISSUED) == CITE
    raw = f"Answer ({reference})."
    [match] = issued_cell_spans(raw, ISSUED)
    assert raw[match.start : match.end] == ID and match.canonical == CITE


@pytest.mark.parametrize(
    "bad",
    [
        ID[:-1],
        ID + "0",
        "x" + ID,
        ID + "_",
        ID + str.upper("x"),
        ID[:-1] + "e",
        "doc/" + ID,
        ID + ".pdf",
        "some-" + ID,
        "/path#" + ID,
        ID.upper(),
        ID.replace("-", "–"),
        f"【{ID}]",
        f"[{ID}】",
        f"【{ID}",
        ID + "]",
    ],
)
def test_no_partial_edited_unissued_or_mismatched_ids(bad):
    assert not list(issued_cell_spans(bad, ISSUED))
    with pytest.raises(ValueError):
        one_cell_citation(bad, ISSUED)


def test_multiple_citations_are_distinct_and_require_own_lookup():
    at_end = f"{ID}."
    raw = f"Data【book.md:L3-L8】【{ID}】【{SECOND}】. Compare [{ID}; {SECOND}]. Then {at_end}"
    assert [raw[m.start : m.end] for m in issued_cell_spans(raw, ISSUED)] == [ID, SECOND, ID, SECOND, ID]
    with pytest.raises(ValueError):
        one_cell_citation(f"[{ID}; {SECOND}]", ISSUED)
    for bad in [f"{ID}, book.md:L10", f"[arbitrary words;{ID}]", f"[{ID}; cell-0000000000000000]", None]:
        with pytest.raises(ValueError):
            one_cell_citation(bad, ISSUED)


def test_wrapper_uses_only_issued_proofs():
    server = FolderCellCitationServer.__new__(FolderCellCitationServer)
    server.issued = dict(ISSUED)
    assert server.call("resolve_cell_citation", {"citation": f"【{ID}】"}) == ISSUED[CITE]
    server.issued.clear()
    with pytest.raises(ValueError):
        server.call("resolve_cell_citation", {"citation": f"【{ID}】"})
