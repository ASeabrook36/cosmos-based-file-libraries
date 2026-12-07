"""Display one evaluated native spreadsheet citation and verify it again from the original bytes."""

import argparse
import json
from pathlib import Path

from .receipts import reopen_original
from .selection import OUT


def show(card_id):
    forms = sorted((OUT / "original-review").glob("blind-*.json"))
    cards = {c["id"]: c for form in forms for c in json.loads(form.read_bytes())["cards"]}
    if card_id not in cards:
        raise SystemExit("Choose one of the reviewed IDs: " + ", ".join(sorted(cards)))
    card = cards[card_id]
    receipt = card["claim"]
    if not Path(card["original"]).is_file():
        raise SystemExit("The original StatSheets cache is absent. Rebuild it using the merged_headers README.")
    if not reopen_original(card["original"], receipt):
        raise SystemExit("This receipt failed the original revision or coordinate check.")
    return {
        "source": card["url"],
        "verifiedRevision": receipt["revision"],
        "worksheet": receipt["sheet"],
        "ordinaryCell": {"address": receipt["cell"], "text": receipt["value"]},
        "governingParent": {"address": receipt["anchor"], "physicalSpan": receipt["merge"], "text": receipt["header"]},
        "governingChild": {"address": receipt["child"], "text": receipt["childText"]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card", nargs="?", default="008247d0abd411c7")
    print(json.dumps(show(parser.parse_args().card), ensure_ascii=False, indent=2))
