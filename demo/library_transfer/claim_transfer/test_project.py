from demo.library_transfer.claim_transfer.project import Binding, cell_row


def test_ragged_grid_cells_reopen_the_header_and_row_identifier():
    text = "Year | Rate\n2025 | 10%\n2026"
    b = Binding("d", "Source", text)
    b.grid(
        "native",
        [
            cell_row(0, ["Year", "Rate"], [True, True]),
            cell_row(12, ["2025", "10%"], [False, False]),
            cell_row(23, ["2026"], [False]),
        ],
    )
    p = b.build()
    unit = next(
        u
        for u in p["units"]
        if text[p["elements"][u["body"][0]]["start"] : p["elements"][u["body"][0]]["end"]] == "10%"
    )
    assert [text[p["elements"][v]["start"] : p["elements"][v]["end"]] for v in unit["context"]] == ["Rate", "2025"]


def test_nonmatching_paper_heading_does_not_inherit_old_subject():
    text = "Methods\nText A.\nResults ::: Trial\nText B."
    b = Binding("d", "Paper", text)
    for name, path in [("Methods", ("Methods",)), ("Results ::: Trial", ("Results", "Trial"))]:
        a = text.index(name)
        b.add(a, a + len(name), "section", "published paper structure", len(path), path=path)
    p = b.build()
    u = p["units"][-1]
    assert [text[p["elements"][k]["start"] : p["elements"][k]["end"]] for k in u["context"]] == ["Results ::: Trial"]
