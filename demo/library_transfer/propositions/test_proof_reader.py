import hashlib

import pytest

from demo.library_transfer.propositions.reader import ProofIndex
from demo.library_transfer.reader import DenseEncoder, Engine


def test_only_verbatim_anchored_proof_is_exposed(tmp_path):
    text = "# Transit\nThe normal pass costs four dollars. Children under five travel free.\n"
    file = tmp_path / "transit.md"
    file.write_text(text)
    sentence = "Children under five travel free."
    line = text.splitlines()[1]
    lo = line.index(sentence)
    entry = {
        "document": file.name,
        "revision": hashlib.sha256(file.read_bytes()).hexdigest(),
        "claim": "Secret index-only rewording",
        "query": "child fare",
        "spans": [{"line": 2, "start": lo, "end": lo + len(sentence), "text": sentence}],
    }
    with DenseEncoder() as enc:
        engine = Engine(tmp_path, enc)
        try:
            with pytest.raises(ValueError, match="Stale"):
                ProofIndex(engine, [{**entry, "revision": "0" * 64}])
            with pytest.raises(ValueError, match="Mismatched"):
                ProofIndex(engine, [{**entry, "spans": [{**entry["spans"][0], "text": "wrong words"}]}])
            reader = ProofIndex(engine, [entry])
            try:
                got = reader.packet("What is the child fare?", "proof", 72)
                assert sentence in got["text"] and "Secret index-only" not in got["text"] and got["tokens"] <= 72
                assert any(s["start_char"] == lo and s["text"] == sentence for s in got["sources"])
            finally:
                reader.close()
        finally:
            engine.close()
