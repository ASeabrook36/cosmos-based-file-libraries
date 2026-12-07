from demo.library_transfer.financial_pdf_rows.physical import parse


def test_aligned_original_rows_have_headers_and_units():
    raw=("Consolidated balance sheets\n(in millions)\n"
         "                            2022       2021\n"
         "Cash and equivalents         123        130\n"
         "Current liabilities          765        780\n")
    rows=parse(raw)
    assert len(rows)==2
    for r in rows:
        assert set(r["context"])=={"header","unit","title"}
        assert raw[r["start"]:r["end"]].lstrip().startswith(r["label"])
        _,a,b=r["context"]["header"];assert "2022" in raw[a:b] and "2021" in raw[a:b]


def test_ordinary_prose_numbered_sentences_are_not_aligned_rows():
    assert parse("In 2022 revenue increased 25 percent.\nWe also added 52 new stores.\n")==[]
    assert parse("2022     2021\nThis lone entry                22\n")==[]
