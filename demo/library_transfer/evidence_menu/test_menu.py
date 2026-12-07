import hashlib
from copy import deepcopy

import pytest

from demo.library_transfer.evidence_menu.reader import MenuReader, batch_open, render_menu
from demo.library_transfer.evidence_menu.service import MenuServer, dispatch
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens


def test_two_menus_offer_the_same_priced_originals_and_verify_the_batch(tmp_path):
    f = tmp_path / "note.md"
    f.write_text("# Shop\nRoutine inspections use silver seals.\nStandards\nWet inspections require cobalt seals.\n")
    sha = hashlib.sha256(f.read_bytes()).hexdigest()
    rows = [
        dict(document=f.name, start_line=n, end_line=n, source_sha256=sha, text=note)
        for n, note in ((2, "Routine inspection seal policy"), (4, "Wet day special handling for inspection seals"))
    ]
    with DenseEncoder() as enc:
        e = Engine(tmp_path, enc)
        reader = MenuReader(e, rows)
        try:
            m = reader.menu("Compare inspections on ordinary and wet days.")
            ids = [o["id"] for o in m["options"]]
            assert len(ids) == 2
            for o in m["options"]:
                assert tokens(o["preview"]) == tokens(o["description"])
                assert o["preview"] in o["view"]["text"]
            for mode in ("preview", "description"):
                menu = MenuServer(reader, tmp_path, mode)
                listing = menu.call("search_options", {"query": "Compare inspections on ordinary and wet days."})
                assert listing["options"] == render_menu(m, mode)
                v = menu.call("open_ranges", {"menu": listing["menu"], "choices": ids})
                assert "silver seals" in v["evidence"] and "cobalt seals" in v["evidence"]
                assert all(r["text"] not in v["evidence"] for r in rows)
                assert v["revisions"] == {f.name: sha}
            opened = dispatch(m, [ids[0], "bad", ids[0], ids[1]], tmp_path)
            assert opened["selected"] == ids and opened["rejected"] == ["bad", ids[0]]
            assert opened["tokens"] <= opened["sumPrices"] <= 900
            changed = deepcopy(m)
            changed["options"][0]["view"]["sources"][0]["text"] = "made-up text"
            with pytest.raises(ValueError, match="differs"):
                batch_open(changed, ids, tmp_path)
            f.write_text("Replaced library")
            with pytest.raises(ValueError, match="revision changed"):
                batch_open(m, ids, tmp_path)
        finally:
            reader.close()
            e.close()
