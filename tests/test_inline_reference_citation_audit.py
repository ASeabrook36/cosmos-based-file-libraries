import pytest

from demo.inline_reference.assess import paths
from demo.inline_reference.citation_audit import CitationParser, classify, read_key


@pytest.fixture
def parser():
    return CitationParser(
        {"north.md": ["# North Register"] + ["body"] * 24, "south.md": ["# South Register"] + ["body"] * 24}
    )


def classify_text(p, text):
    mentioned, pointed, diagnostics = p.parse(text)
    options = [{("north.md", 6), ("north.md", 7), ("north.md", 8)}, {("north.md", 17)}]
    return classify(options, mentioned, pointed, diagnostics)


@pytest.mark.parametrize(
    "text",
    [
        "See `north.md:L6-L8`.",
        "*north.md* L6–L8.",
        "_North Register_ L17.",
        "[North Register](north.md#L17).",
        "Lines 6–8 of the North Register.",
        "South Register L17; North Register, entry A7, lines 6–7 and 8.",
        "North Register: 17.",
        "South Register, lines 5–8, and North Register (line 17).",
        "(north.md:6, 7 and 8.)",
    ],
)
def test_file_title_and_range_lists(parser, text):
    assert classify_text(parser, text) == "coversTarget"


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("See South Register, entry A7, lines 6–8.", "onlyOtherDocumentNamed"),
        ("Use A7 in the North Register.", "targetNamedWithoutLocatedLines"),
        ("North Register, 3 July. South Register:L17.", "targetNamedWithoutLocatedLines"),
        ("North Register, lines 2–4, 6 and 18.", "targetLinesIncomplete"),
        ("north.md:L17-L42", "targetRangeInvalid"),
        ("north.md:L8-L6", "targetRangeInvalid"),
        ("west.md:L6-L8", "unresolvedLocator"),
        ("Agent used P0060 to check.", "unresolvedLocator"),
        ("No citation.", "noRecognizedOriginalCitation"),
    ],
)
def test_wrong_directory_missing_and_invalid_locations(parser, text, status):
    assert classify_text(parser, text) == status


def test_duplicate_title_does_not_disambiguate_doc():
    parser = CitationParser({"alpha.md": ["# North Register"], "beta.md": ["# North Register"]})
    mentioned, coords, diagnostics = parser.parse("North Register, line 1.")
    assert not mentioned and not coords and diagnostics["ambiguousNames"] == ["north register"]


@pytest.mark.parametrize("transfer", [False, True])
def test_only_documented_directory_claims_count(transfer):
    _, claims = read_key(paths(transfer)["fixture"])
    assert claims
    assert not claims["t14" if transfer else "q13"]
    assert len(claims["t01" if transfer else "q01"]) == 1
