"""Check every frozen opening and one matched source read against the actual product before live model sessions."""

import tempfile
from pathlib import Path

from demo.library_transfer.eval import study

from . import product as p
from .transport import BoundServer


def run():
    _, qs = study.verify_seal(p.OUT)
    bank = study.read(p.OUT / "source-bank.json")
    result = []
    with tempfile.TemporaryDirectory(prefix="mixed-usability-source-") as tmp:
        for key, q in qs.items():
            choice = next(
                o for o in bank[key]["actualCompactResponse"]["structuredContent"]["openings"] if o["kind"] == "nearby"
            )
            native = bank[key]["compactControls"][choice["ref"]]
            receipts = []
            for arm in ("compact", "detailed"):
                folder = Path(tmp) / (key + "-" + arm)
                folder.mkdir()
                reader = BoundServer(p.OUT, arm, folder / "source-1.jsonl")
                reader.initialized = reader.ready = True
                try:
                    tool, args = ("open_result", dict(ref=choice["ref"])) if arm == "compact" else native
                    r = p.request(reader, tool, args)
                    assert r["content"][0]["text"]
                    checked = study.read(folder / "source-1.jsonl")
                    receipts.append(checked)
                finally:
                    reader.stack.close()
            assert (
                receipts[0]["canonical"] == receipts[1]["canonical"]
                and receipts[0]["sourceTokens"] == receipts[1]["sourceTokens"]
            )
            assert receipts[0]["originalSHA"] == receipts[1]["originalSHA"]
            result.append(
                dict(
                    id=key,
                    sourceTokens=receipts[0]["sourceTokens"],
                    openingTokens=q["sourceTokens"],
                    canonical=study.qc.digest(receipts[0]["canonical"].encode()),
                    originalSHA=receipts[0]["originalSHA"],
                )
            )
    study.write_once(p.OUT / "source-parity.json", dict(freeze=study.filehash(p.OUT / "freeze.json"), opens=result))


if __name__ == "__main__":
    run()
