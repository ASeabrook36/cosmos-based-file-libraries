from fli_demo.citation_shorthand import expand_same_file


def test_only_expands_explicit_continued_ranges_under_their_named_document():
    before = "Asked in 2022, 100 [a.xlsx.md:L1-L3, L6; L9–L11, b.md:L8, L12]. Later L25 was blank."
    after = (
        "Asked in 2022, 100 [a.xlsx.md:L1-L3, a.xlsx.md:L6; a.xlsx.md:L9–L11, b.md:L8, b.md:L12]. Later L25 was blank."
    )
    assert expand_same_file(before) == after
    assert expand_same_file(after) == after


def test_no_inferred_reference_across_sentences_intervening_text_or_malformed_tokens():
    for text in ("[book.md:L2], L6", "book.md:L2 and L6", "book.md:L2; line L6", "book.md:L3, L5tag", "L2; L9"):
        assert expand_same_file(text) == text
