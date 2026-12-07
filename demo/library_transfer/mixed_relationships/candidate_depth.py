"""Recover genuine ranked candidates for the completed mixed trials without opening any grading key."""

import argparse
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables import outcomes, prepare, reader, serving
from demo.library_transfer.reader import DenseEncoder

from . import search


def run(panel):
    base = search.ROOT / panel
    folder = base / "whole-library"
    sealed = study.read(folder / "complete.json")
    dest = base / "candidate-depth"
    query = study.read(base / "questions.json")
    with patch.object(prepare, "CACHE", search.ROOT / "blobs"):
        lib = search.library(base)
    with DenseEncoder(prepare.DATA / f"mixed-relationship-index-{panel}.sqlite") as encoder:
        ix = serving.Search(lib, encoder)
        try:
            path = dest / "rankings.json.gz"
            entries = []
            for q in query:
                uid = q["id"]
                vector = encoder.encode([q["question"]])[0]
                scores = ix.index["flat"].scores(q["question"], vector)
                endpoints = ix.index["parts"].scores(q["question"], vector)
                guarded, route, _ = ix.guarded(q["question"], vector, scores)
                methods = {
                    "flat": ix.ordinary("flat", scores),
                    "nearby": ix.ordinary("nearby", scores),
                    "guarded": guarded,
                    "independent": ix.matched("independent", endpoints),
                    "linked": ix.matched("linked", endpoints),
                }
                original = folder / (prepare.sha(uid)[:20] + ".json.gz")
                assert study.filehash(original) == sealed["questions"][uid]
                old = outcomes.load(original)["views"]
                vals = {}
                for arm, groups in methods.items():
                    restored = lib.pack(groups, 900)
                    assert (
                        restored["sha256"] == old[arm + "/900"]["sha256"]
                        and restored["tokens"] == old[arm + "/900"]["tokens"]
                    )
                    vals[arm] = [[[s.document, s.start, s.end] for s in group] for group in groups[:100]]
                entries.append(dict(id=uid, methods=vals, guardedRoute=route))
            dest.mkdir(exist_ok=True)
            reader.store(path, entries)
            study.write_once(
                dest / "seal.json",
                dict(
                    source=study.filehash(folder / "complete.json"),
                    questions=study.filehash(base / "questions.json"),
                    implementation=study.filehash(Path(__file__)),
                    rankings=study.filehash(path),
                    verified900=len(entries) * len(methods),
                ),
            )
        finally:
            ix.close()
    print(panel, len(entries), "rankings verified against every historical 900-token opening", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=["A", "B"])
    run(p.parse_args().panel)
