"""Build identical candidate sets for both navigation displays from neutral questions and source-bound notes."""

import argparse
from pathlib import Path
from time import perf_counter

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens

from .reader import MenuReader, render_menu


def prepare(corpus, ingest, questions, output, cache):
    validate(corpus, ingest)
    neutral = study.read(questions)
    if any(set(q) != {"id", "question"} for q in neutral):
        raise ValueError("Only neutral question IDs and question text may enter the menu builder")
    packets = []
    wall = []
    with DenseEncoder(cache) as enc:
        e = Engine(corpus, enc)
        start = perf_counter()
        reader = MenuReader(e, study.read(ingest / "records.json"))
        intake = (perf_counter() - start) * 1000
        try:
            for q in neutral:
                menu = reader.menu(q["question"])
                ms = menu.pop("searchMs")
                packets.append({**q, **menu})
                wall.append({"id": q["id"], "searchMs": ms})
                assert all(tokens(o["preview"]) == tokens(o["description"]) for o in menu["options"])
        finally:
            reader.close()
            e.close()
    study.write_once(output / "menus.json", packets)
    if not (output / "menu-timing.json").exists():
        study.write_once(output / "menu-timing.json", {"extraMenuIndexBuildMs": intake, "perQuery": wall})
    study.write_once(
        output / "menu-provenance.json",
        {
            "questionsSHA256": study.filehash(questions),
            "catalogueSHA256": study.filehash(ingest / "records.json"),
            "sourceSHA256": study.read(ingest / "design.json")["sourceSHA256"],
            "optionsSHA256": study.filehash(output / "menus.json"),
            "optionCounts": [len(m["options"]) for m in packets],
            "menuTokens": {
                mode: [tokens(render_menu(m, mode)) for m in packets] for mode in ("preview", "description")
            },
            "indexOptions": len(reader.options),
        },
    )
    print(output / "menus.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("corpus", "ingest", "questions", "output", "cache"):
        p.add_argument("--" + k, required=True, type=Path)
    a = p.parse_args()
    prepare(a.corpus, a.ingest, a.questions, a.output, a.cache)
