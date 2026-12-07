"""Exercise scope, fallback, source revision checks and native follow-up receipt replay independently."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bundle_interactive as bundle
import interactive
import interactive_tools
import pytest
import study

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.reader import DenseEncoder, Engine


def fixture(base):
    corpus = base / "corpus"
    corpus.mkdir()
    files = {
        "north.md": "# North garden\n\nThe north iris is indigo.\n\nThe spring invoice was 250 crowns.\n",
        "south.md": "# South garden\n\nThe south iris is apricot.\n\nThe spring invoice was 310 crowns.\n",
        "record.md": "# Isolated notes\n\nThe field station was named Tarragon.\n",
    }
    for name, body in files.items():
        (corpus / name).write_text(body)
    hashes = {doc: study.filehash(corpus / doc) for doc in files}
    study.write_once(base / "design.json", {"sourceSHA256": hashes})
    records = [
        dict(
            document=doc,
            card=doc,
            text="garden iris shade and spring spending",
            start_line=i,
            end_line=i,
            source_sha256=hashes[doc],
        )
        for doc in ["north.md", "south.md"]
        for i in [3, 5]
    ]
    study.write_once(base / "records.json", records)
    return corpus, records


def test_window_and_search():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        corpus, records = fixture(root)
        validate(corpus, root)
        with DenseEncoder() as enc:
            original = Engine(corpus, enc)
            e = bundle.BundleEngine(corpus, enc, records)
            try:
                for arm, cap in bundle.BUDGETS.items():
                    view = e.packet("iris shade and invoice", arm)
                    assert view["retriever"] == "bundle" and view["tokens"] <= cap
                    for doc, word in [("north.md", "indigo"), ("south.md", "apricot")]:
                        view = e.packet("iris shade and invoice", arm, document=doc)
                        assert {x["document"] for x in view["sources"]} == {doc} and word in view["text"]
                        assert {x["start_line"] for x in view["sources"]} == {3, 5}
                    fallback = e.packet("field station", arm, document="record.md")
                    assert fallback["retriever"] == "structure-fallback" and "Tarragon" in fallback["text"]
                    assert (
                        fallback["text"]
                        == original.packet("field station", "structure", cap, document="record.md")["text"]
                    )
                    req = dict(tool="read_source", arm=arm, args=dict(line=3, document="record.md"))
                    assert (
                        interactive_tools.handle(e, req, 900)["text"]
                        == interactive_tools.handle(original, req, 900)["text"]
                    )
                    with pytest.raises(ValueError, match="Unknown source document"):
                        e.packet("field station", arm, document="absent.md")
                for a in ("flat", "nearby"):
                    assert original.packet("garden", a)["text"] == e.packet("garden", a)["text"]
            finally:
                e.close()
                original.close()
        (corpus / "north.md").write_text("Revised copy")
        with pytest.raises(ValueError, match="different revision"):
            validate(corpus, root)


def live_smoke():
    out = study.root_for("bundle-interactive-smoke")
    out.mkdir(exist_ok=True)
    receipt = out / "episode"
    with TemporaryDirectory(dir="/private/tmp", prefix="bundle-smoke-") as f:
        root = Path(f)
        _, _ = fixture(root)
        design = {"cap": 900, "fixture": str(root), "extraRecords": str(root / "records.json")}
        prompt = (
            "Use exactly two search_passages calls. First search for iris and invoice with document=north.md. "
            "Then search for field station with document=record.md. Give the iris color and station name "
            "with line citations."
        )
        with study.context(out, "bundle-interactive-smoke"), patch.object(interactive, "TOOLS", Path(bundle.__file__)):
            interactive.native.WORK.mkdir(parents=True, exist_ok=True)
            with interactive.broker(design, True) as address:
                answer = interactive.episode(
                    receipt, prompt, interactive.native.MODELS["sol"], "bundle760", address, True
                )
            replay = interactive.episode(receipt, prompt, interactive.native.MODELS["sol"], "bundle760", None, False)
            assert answer == replay and [c["packet"]["retriever"] for c in answer["followups"]] == [
                "bundle",
                "structure-fallback",
            ]
            assert "tarragon" in answer["answer"].lower() and "indigo" in answer["answer"].lower()
            assert answer["followupCalls"] == 2
            study.write_once(out / "check.json", answer)
            # Copy the recorded attempt, deliberately alter its source ledger, and ensure replay rejects it.
            with TemporaryDirectory() as tampered:
                bad = Path(tampered)
                for p in receipt.iterdir():
                    (bad / p.name).write_bytes(p.read_bytes())
                ledger = bad / "source-1.jsonl"
                ledger.write_text(ledger.read_text().replace("indigo", "white"))
                with pytest.raises(AssertionError):
                    interactive.episode(bad, prompt, interactive.native.MODELS["sol"], "bundle760", None, False)
        print("Verified native grouped and fallback retrieval, exact ledger replay and tamper rejection.", flush=True)


if __name__ == "__main__":
    live_smoke()
