"""Retain incomplete judge receipts so the frozen runner can repeat their unchanged prompts."""

import json
from pathlib import Path

from demo.library_transfer.eval import study

STAGE = "scoped-a"


def quarantine():
    published = study.root_for(STAGE)
    local = Path("/private/tmp") / f"fli-library-transfer-{STAGE}-20261206"
    n = 0
    for receipt in sorted((published / "sessions/review").glob("*/receipt.json")):
        name = receipt.parent.name
        private = local / "sessions/review" / name
        prompt = (private / "input.txt").read_text()
        input_cards = json.loads(prompt[prompt.rindex("\n[") + 1 :])
        rec = json.loads(receipt.read_text())
        expected = sorted(c["caseId"] for c in input_cards)
        returned = sorted(c["caseId"] for c in rec["decision"]["cases"])
        if expected == returned:
            continue
        for root, origin in ((published, receipt.parent), (local, private)):
            archive = root / "incomplete-judge-returns" / (name + "-" + rec["thread"])
            assert not archive.exists()
            archive.parent.mkdir(exist_ok=True)
            origin.rename(archive)
        n += 1
        print(name, "requested", expected, "returned", returned, flush=True)
    print("archived", n, "malformed judge returns", flush=True)


if __name__ == "__main__":
    quarantine()
