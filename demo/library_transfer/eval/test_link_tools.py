import json

import link_interactive
import pytest

from demo.library_transfer.reader import DenseEncoder


def test_authored_link_global_and_explicit_file_scope(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    docs = {
        "ledger.md": ("Aurelia Ledger", "Aurelia Ledger directs readers to Harbor Contract for handling fees."),
        "harbor.md": ("Harbor Contract", "The harbor handling fee is 43 coins."),
        "storage.md": ("Storage Notes", "The charge for green boxes is five tokens."),
    }
    for doc, (title, body) in docs.items():
        (corpus / doc).write_text(f"# {title}\n\n{body}")
    meta = {doc: {"title": title} for doc, (title, _) in docs.items()}
    (tmp_path / "provenance.json").write_text(json.dumps({"files": meta}))
    with DenseEncoder() as enc:
        lib = link_interactive.LinkScope(corpus, enc)
        try:
            global_route = lib.routes[None]
            assert any(lib.atoms[k].doc == "ledger.md" and dest == "harbor.md" for k, dest in global_route.edges)
            question = "What handling fee does Aurelia Ledger direct readers to?"
            for arm in ("flat", "nearby", "named", "linked"):
                view = lib.packet(question, arm)
                assert view["resolvedDocument"] is None
                expected = (
                    global_route.packet(question, arm)
                    if arm in {"named", "linked"}
                    else lib.library.global_index.packet(question, arm)
                )
                assert view["sources"] == expected["sources"]
                scoped = lib.packet(question, arm, document="ledger.md")
                assert {x["document"] for x in scoped["sources"]} == {"ledger.md"}
                assert "43 coins" not in scoped["text"]
                via_title = lib.packet("Source: Harbor Contract. How much?", arm)
                assert via_title["resolvedDocument"] == "harbor.md" and "43 coins" in via_title["text"]
                with pytest.raises(ValueError, match="Unknown source document"):
                    lib.packet(question, arm, document="absent.md")
            view = lib.packet(question, "linked")
            assert "directs readers" in view["text"] and "43 coins" in view["text"]
        finally:
            lib.close()
