import numpy as np

from demo.library_transfer.claim_evidence import page, reader, row_identity


class Encoder:
    def encode(self, texts):
        return np.array([[1., 0.] for _ in texts], dtype=np.float32)


def original():
    def cell(y, x, value, header=False, span=1):
        prefix = "header_cell" if header else "cell"
        return {"id": f"{prefix}_0_{y}_{x}", "is_header": header, "value": value, "row_span": str(span)}
    rows = [[cell(0, x, label, True) for x, label in enumerate(("Year", "Party", "Candidate", "Votes"))]]
    for y, name in enumerate(("Tom", "Sam", "Joe", "Ann"), 1):
        rows.append([cell(y, 0, str(2000 + y)), cell(y, 1, "East" if y % 2 else "West"),
                     cell(y, 2, f"[[{name}|{name}]]"), cell(y, 3, str(y*200))])
    return {"title": "Election", "order": ["table_0", "sentence_0"], "table_0": {"table": rows},
            "sentence_0": "An ordinary sentence."}


def test_physical_identity_and_equal_cost_same_column_donor():
    raw = original()
    obj = page.build(raw)
    ri = row_identity.RowIndex(raw, obj)
    proposed = list(ri.options("cell_0_1_3", {"cell_0_1_0", "header_cell_0_0_3"}))
    first = proposed[0]
    assert first["row"] != first["otherRow"]
    assert "cell_0_1_2" in first["true"] and "header_cell_0_0_2" in first["true"]
    assert len(first["fieldIds"]) == 2
    assert set(first["true"]) & set(first["shifted"]) == {"header_cell_0_0_1", "header_cell_0_0_2"}
    assert list(ri.options("sentence_0", set())) == []


def test_immutable_original_body_hits_and_unmodified_prose():
    raw = original()
    obj = page.build(raw)
    ri = row_identity.RowIndex(raw, obj)
    idx = reader.Index([obj], Encoder())
    try:
        ids = {k: i for i, (_, k, _) in enumerate(idx.units)}
        ranking = list(range(len(idx.windows[190])))
        for target in ("sentence_0", "cell_0_1_3"):
            seed = [ids[target]]
            base = idx.structured("governing", ranking, seed, 160)
            pkts, trace = row_identity.row_packets(idx, [ri], ranking, seed, 160)
            assert all(p.used <= 160 for p in pkts.values())
            if target == "sentence_0":
                assert all(p.parts == base.parts for p in pkts.values())
            else:
                assert trace["seeds"][0]["reason"] == "matched"
                assert pkts["rowIdentity"].parts[0] != pkts["rowDisplaced"].parts[0]
                for p in pkts.values():
                    assert set(base.blocks[0]) <= set(p.blocks[0])
    finally:
        idx.close()


def test_spanning_field_is_available_below_its_source_row():
    raw = original()
    rows = raw["table_0"]["table"]
    rows[1][2]["row_span"] = "2"
    del rows[2][2]
    ri = row_identity.RowIndex(raw, page.build(raw))
    opts = list(ri.options("cell_0_2_3", {"cell_0_2_0"}))
    assert any("cell_0_1_2" in op["fieldIds"] for op in opts)
