"""Freeze the choice of a text or rendered-page response before access to PDF answer grades."""

import argparse
import gzip
import json
import re
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import ocr_control, prepare, search

VISUAL = re.compile(
    r"\b(chart|diagram|graph|figure|photograph|picture|map|logo|color|colour|axis|axes|legend)s?\b", re.I
)
QUANTITY = re.compile(
    r"\b(how many|how much|percent\w*|ratio|amount|value|total|largest|highest|lowest|smallest|"
    r"difference|change|compare)\b",
    re.I,
)
COLUMN = re.compile(r"\S(?: {2,}|\t+)\S")
NUMBER = re.compile(r"(?<!\w)\d[\d,.]*")


def facts(original, visible):
    # Multiple printed columns on several distinct rows are evidence for a grid.
    numeric_rows = sum(bool(COLUMN.search(line)) and len(NUMBER.findall(line)) >= 2 for line in visible.splitlines())
    return {
        "scan": tokens(original.strip()) < 20,
        "littleReadableText": tokens(visible.strip()) < 20,
        "numericGrid": numeric_rows >= 3,
    }


def choose(hints, visual, quantity):
    needs_image = visual or hints["littleReadableText"] or (quantity and (hints["scan"] or hints["numericGrid"]))
    return "pageImage" if needs_image else "flat1900"


def freeze(repaired):
    source = ocr_control.OUT if repaired else prepare.OUT
    root = source / "adaptive-page"
    root.mkdir(exist_ok=True)
    openings = sorted(source.glob("[AB]/openings/*.json.gz"))
    assert len(openings) == 28
    study.write_once(
        root / "freeze.json",
        {
            "implementation": study.filehash(Path(__file__)),
            "sourceIndex": study.filehash(Path(search.__file__)),
            "protocol": study.filehash(Path(__file__).with_name("page_choice.md")),
            "inputs": {str(f.relative_to(source)): study.filehash(f) for f in openings},
        },
    )
    rows = []
    for file in openings:
        doc = json.loads(gzip.decompress(file.read_bytes()))
        original = search.read_pages(doc["document"])
        visible = ocr_control.recognize(doc["document"]) if repaired else original
        pages = [facts(a, b) for a, b in zip(original, visible, strict=True)]
        anywhere = {k: any(page[k] for page in pages) for k in pages[0]}
        for r in doc["rows"]:
            visual = bool(VISUAL.search(r["question"]))
            quantity = bool(QUANTITY.search(r["question"]))
            page = r["lookup"]["firstPage"]
            local = pages[page - 1]
            if r["native"]:
                assert r["image"]["physicalPage"] == page
            choices = {
                "region": choose(local, visual, quantity),
                "file": choose(anywhere, visual, quantity),
                "question": "pageImage" if visual else "flat1900",
            }
            rows.append(
                dict(
                    id=r["id"],
                    file=doc["document"],
                    panel=file.parents[1].name,
                    page=page,
                    native=r["native"],
                    visual=visual,
                    quantity=quantity,
                    local=local,
                    fileFeatures=anywhere,
                    choices=choices,
                )
            )
    assert len(rows) == len({r["id"] for r in rows}) == 226
    counts = {name: dict(Counter(r["choices"][name] for r in rows if r["native"])) for name in rows[0]["choices"]}
    study.write_once(root / "choices.json", dict(nativeChoices=counts, rows=rows))
    print(source.name, counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocr", action="store_true")
    freeze(parser.parse_args().ocr)
