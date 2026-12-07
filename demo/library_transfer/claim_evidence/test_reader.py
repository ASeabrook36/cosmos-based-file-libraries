import numpy as np

from . import page, reader, search


class LocalTestEncoder:
    def encode(self, texts):
        return np.array([[1.0, 0.0] for _ in texts], dtype=np.float32)


def original():
    return page.build(
        dict(
            title="Inventory",
            order=["section_0", "sentence_0", "table_0"],
            section_0=dict(value="Warehouse", level=2),
            sentence_0="The inventory was reviewed.",
            table_0=dict(
                table=[
                    [
                        dict(id="header_cell_0_0_0", value="Item", is_header=True),
                        dict(id="header_cell_0_0_1", value="FY 2022", is_header=True),
                    ],
                    [
                        dict(id="header_cell_0_1_0", value="Axles", is_header=True),
                        dict(id="cell_0_1_1", value="18", is_header=False),
                    ],
                ]
            ),
        )
    )


def test_full_original_elements_require_displayed_characters():
    p = original()
    ix = reader.Index([p], LocalTestEncoder())
    try:
        packet = reader.Packet([p])
        s = ix.span(0, "sentence_0")
        assert packet.add([reader.Span(0, s.start, s.end - 1)], 100)
        partial = search.visible(ix, packet)
        assert "Inventory_sentence_0" in partial["partial"]
        assert "Inventory_sentence_0" not in partial["visible"]
        assert packet.add([reader.Span(0, s.end - 1, s.end)], 100)
        assert "Inventory_sentence_0" in search.visible(ix, packet)["visible"]
    finally:
        ix.close()


def test_return_units_reopen_and_respect_the_initial_budget():
    ix = reader.Index([original()], LocalTestEncoder())
    try:
        q = "Inventory Axles 18 FY 2022"
        base = np.argsort(-ix.flat[190].scores(q, np.array([1.0, 0.0]))).tolist()
        hit = next(i for i, (_, k, _) in enumerate(ix.units) if k == "cell_0_1_1")
        assert hit in ix.lexical(q, "governing", base)
        normal = ix.structured("governing", base, [hit], 160)
        ctx = search.visible(ix, normal)
        assert normal.used <= 160
        assert {
            "Inventory_cell_0_1_1",
            "Inventory_header_cell_0_0_1",
            "Inventory_header_cell_0_1_0",
            "Inventory_title",
            "Inventory_section_0",
        } <= set(ctx["visible"])
        for arm in ("bodyOnly", "governing"):
            for cap in (24, 160):
                pack = ix.structured(arm, base, [hit], cap, physical=arm == "governing")
                assert search.visible(ix, pack)["sourceTokens"] <= cap
    finally:
        ix.close()
