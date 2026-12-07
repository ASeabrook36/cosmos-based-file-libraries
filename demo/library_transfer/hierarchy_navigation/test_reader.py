import hashlib
import json
from types import SimpleNamespace

import pytest

from demo.library_transfer.reader.test_reader import TestEncoder as Encoder

from .ranges import Originals
from .reader import CAP, File
from .transport import Proxy


def test_same_opening_matched_prices_and_native_boundaries(tmp_path):
    text = "# Program\n" + "".join(
        f"\n## Chapter {chapter}\n\n"
        + "".join(
            f"### Topic {topic}\n"
            + ("Local details about astronomy. " * 27)
            + (" The blue regulator controls torque." if topic == 2 else "")
            + "\n"
            for topic in range(1, 5)
        )
        for chapter in range(1, 5)
    )
    doc = "guide.md"
    (tmp_path / doc).write_text(text)
    checksum = hashlib.sha256(text.encode()).hexdigest()
    enc = Encoder()
    f = File(doc, text, checksum, enc)
    try:
        q = "What does the blue regulator control?"
        packets = f.offers(q, enc.encode([q])[0])
    finally:
        f.close()
    base, auth = packets["windows"], packets["headings"]
    assert base["opening"] == auth["opening"]
    assert list(base["options"]) == list(auth["options"])
    assert any(v["kind"] == "section" for v in auth["options"].values())
    assert any(v["kind"] == "chapter" for v in auth["options"].values())
    assert any(not v["sameSpan"] for v in auth["options"].values())
    bound = {"openingTokens": auth["opening"]["tokens"], "document": doc, "arms": {}}
    originals = Originals(tmp_path, {doc: checksum})
    for arm, p in packets.items():
        options = {}
        for idx, v in p["options"].items():
            s = v["view"]["sources"][0]
            interval = [s["absolute_start"], s["absolute_end"]]
            assert originals.view(doc, *interval) == v["view"]
            assert v["cost"] == base["options"][idx]["cost"]
            options[idx] = {**{k: v[k] for k in ("kind", "sourceKind", "sameSpan", "cost")}, "range": interval}
        bound["arms"][arm] = options
    bank = tmp_path / "menu.json"
    bank.write_text(
        json.dumps({"sourceCap": CAP, "corpus": str(tmp_path), "documents": {doc: checksum}, "queries": {"X": bound}})
    )
    folder = tmp_path / "X-headings"
    folder.mkdir()
    proxy = Proxy(SimpleNamespace(socket=bank, ledger=folder / "source.jsonl", arm="headings"))
    ids = list(bound["arms"]["headings"])
    assert proxy.call("read_source", {"option": ids[0]})["text"] == auth["options"][ids[0]]["view"]["text"]
    with pytest.raises(ValueError):
        proxy.call("read_source", {"option": ids[0]})
    proxy.call("read_source", {"option": ids[1]})
    with pytest.raises(ValueError):
        proxy.call("read_source", {"option": ids[2]})
