import pytest

from demo.library_transfer.claim_evidence.page import build, grid, visible


def cell(ident, value, h=False, w=1, d=1):
    return {"id": ident, "value": value, "is_header": h, "column_span": str(w), "row_span": str(d)}


def page(**blocks):
    return {"title": "Café", "order": list(blocks), **blocks}


def supports(document, body):
    return next(u["context"] for u in document["units"] if u["body"] == [body])


def test_real_link_notation_and_ordered_unicode_ranges():
    assert visible("A [[Place_name|café]] and [[Place_name|C]] in [[Other_Place]].") == (
        "A café and C in Other Place.", ["Place_name", "Other_Place"])
    doc = build(page(sentence_0="A [[Place#One|ç]] and [[Place#One|ç]].",
                     section_0={"level": 2, "value": "A"}, section_1={"level": 3, "value": "B"},
                     sentence_1="Repeated", section_2={"level": 2, "value": "C"}, sentence_2="Repeated"))
    assert doc["text"] == "Café\nA ç and ç.\nA\nB\nRepeated\nC\nRepeated"
    assert supports(doc, "sentence_1") == ["title", "section_0", "section_1"]
    assert supports(doc, "sentence_2") == ["title", "section_2"]
    assert doc["units"][0]["links"] == ["Place#One"]
    for ident in ("sentence_1", "sentence_2"):
        e = doc["elements"][ident]
        assert doc["text"][e["start"]:e["end"]] == "Repeated"
    assert doc["elements"]["sentence_1"]["start"] != doc["elements"]["sentence_2"]["start"]


def test_nested_list_has_only_live_parents():
    items = [{"id": f"item_0_{i}", "value": str(i), "level": level} for i, level in enumerate([0, 1, 2, 1, 0])]
    doc = build(page(list_0={"type": "unordered_list", "list": items}, sentence_0="End"))
    assert supports(doc, "item_0_2") == ["title", "item_0_0", "item_0_1"]
    assert supports(doc, "item_0_3") == ["title", "item_0_0"]
    assert supports(doc, "item_0_4") == supports(doc, "sentence_0") == ["title"]


def test_multirow_multicolumn_and_plain_row_identity():
    rows = [
        [cell("r", "Region", True, d=2), cell("y", "2020", True, w=2)],
        [cell("s", "Sales", True), cell("v", "Volume", True)],
        [cell("w", "West", d=2), cell("s1", "10"), cell("v1", "5")],
        [cell("s2", "9"), cell("v2", "4")],
    ]
    doc = build(page(table_0={"caption": "Totals", "table": rows}))
    assert doc["text"] == "Café\nTotals\nRegion\t2020\nSales\tVolume\nWest\t10\t5\n9\t4"
    assert supports(doc, "v2") == ["title", "table_caption_0", "y", "v", "w"]
    assert supports(doc, "v") == ["title", "table_caption_0", "y"]
    assert "s" not in supports(doc, "v1")
    assert len(doc["units"]) == 10
    assert all(e["end"] > e["start"] for e in doc["elements"].values())


def test_infobox_fields_header_resets_and_empty_cell_addresses():
    rows = [[cell("t", "Building", True, w=4)],
            [cell("h", "Height", True), cell("v", "5"), cell("w", "Width", True), cell("v2", "4")],
            [cell("t2", "Grounds", True, w=4)],
            [cell("a", "Area", True), cell("b", "9"), cell("empty", "")]]
    doc = build(page(table_0={"table": rows}))
    assert supports(doc, "v2") == ["title", "t", "w"]
    assert supports(doc, "b") == ["title", "t2", "a"]
    assert doc["elements"]["empty"]["start"] == doc["elements"]["empty"]["end"]
    assert all(u["body"] != ["empty"] for u in doc["units"])


def test_span_placement_holes_and_unlabelled_numbers():
    rows = [[cell("a", "A"), cell("b", "B", d=0)], [cell("w", "W", w=2)]]
    physical, starts = grid(rows)
    assert starts[1][0][0].left == 2 and physical[1][1].ident == "b"
    doc = build(page(table_0={"table": [[cell("a", "2"), cell("b", "3")]]}))
    assert supports(doc, "b") == ["title"]


def test_invalid_duplicate_source_address_fails_explicitly():
    with pytest.raises(ValueError, match="duplicate"):
        build(page(table_0={"table": [[cell("u", "A"), cell("u", "B")]]}))


def test_publisher_link_split_across_sentence_ids_and_pronunciation_bracket():
    doc = build(page(sentence_0="Consult [[A._Source|A.", sentence_1="Source]] for [[Pronunciation|[aː]]."))
    assert doc["text"] == "Café\nConsult A.\nSource for [aː."
    assert doc["units"][0]["links"] == ["A._Source"]
    assert doc["units"][1]["links"] == ["A._Source", "Pronunciation"]
    assert visible("The residue [[ has no known end.") == ("The residue [[ has no known end.", [])
