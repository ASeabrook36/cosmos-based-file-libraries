import shutil
from pathlib import Path

import numpy as np
import pytest

from demo.library_transfer.scoped.reader import ScopedLibrary

from .native_service import OriginalServer, project


class Encoder:
    def encode(self, texts, **kwargs):
        return np.ones((len(texts), 8), dtype="float32")


def test_original_mixed_files_offer_different_actions(tmp_path):
    fixtures = Path(__file__).resolve().parents[2]
    sources = tmp_path / "originals"
    corpus = tmp_path / "views"
    sources.mkdir()
    corpus.mkdir()
    xlsx = sources / "seed-intake.xlsx"
    word = sources / "breakdown.docx"
    shutil.copyfile(fixtures / "source_context/cell_citation_transfer/originals" / xlsx.name, xlsx)
    shutil.copyfile(fixtures / "table_citation_lab/native/originals" / word.name, word)
    (sources / "novel.txt").write_text("The evening ferry was empty.\nMira watched the water.")
    profiles, inventory = project(sources, corpus)
    expected = {v["file"]: v["kind"] for v in profiles.values()}
    assert expected == {xlsx.name: "declared-grid", word.name: "word", "novel.txt": "lines"}
    lib = ScopedLibrary(corpus, Encoder(), {})
    server = OriginalServer(lib, corpus, sources, profiles)
    try:
        search = server.call(
            "search_library", {"document": xlsx.name + ".md", "query": "Harrier Cress", "max_tokens": 1100}
        )
        assert any(h.get("worksheetCell") for h in search["hits"])
        args = dict(document=xlsx.name + ".md", revision=search["revisions"][xlsx.name + ".md"], cell="C7")
        opened = server.call("open_worksheet_cell", args)
        assert opened["value"] == {"C7": "1"} and opened["rowLabel"] == {"A7": "Harrier Cress"}
        assert [next(iter(h)) for h in opened["headers"]] == ["B4:G4", "B5:C5", "C6"]
        assert opened["original"] == xlsx.name and opened["sourceRevision"] == inventory[xlsx.name]["revision"]
        with pytest.raises(ValueError):
            server.call("open_worksheet_cell", dict(args, cell="Z97"))
        pro = server.call("search_library", {"document": "novel.txt.md", "query": "ferry"})
        assert all(len(h["offers"]) == 1 and h["offers"][0]["kind"] == "nearby" for h in pro["hits"])
        w = server.call(
            "search_library", {"document": word.name + ".md", "query": "breakfast dinner meals", "max_tokens": 900}
        )
        offer = next((h, o) for h in w["hits"] for o in h["offers"] if o["kind"] == "table")
        h, o = offer
        row = server.call(
            "open_evidence",
            dict(
                document=h["document"],
                revision=w["revisions"][h["document"]],
                handle=o["handle"],
                anchor_line=o["anchorLine"],
            ),
        )
        assert [z["role"] for z in row["nativeLocations"]] == ["header", "data"]
        xlsx.write_bytes(b"new source revision")
        with pytest.raises(ValueError, match="Original changed"):
            server.call("open_worksheet_cell", args)
    finally:
        server.close()
        lib.close()
