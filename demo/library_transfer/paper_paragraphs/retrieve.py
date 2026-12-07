"""Run the unchanged paragraph and ordinary search methods on the sealed new source files."""

import argparse
import gzip
import json
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree import nodes, pack
from demo.library_transfer.paragraph_transfer import reader, search
from demo.library_transfer.reader import DenseEncoder

from . import prepare

NATIVE = ["paragraph", "shifted", "flat425", "near425"]
ARMS = [*NATIVE, "flat85", "flat190", "near190"]


def freeze():
    prepare.choose()
    code = [Path(m.__file__) for m in (reader, search, nodes, pack)] + [
        Path(__file__),
        study.TRIAL / "reader/engine.py",
        study.TRIAL / "reader/dense.py",
        study.TRIAL / "reader/encoder_worker.py",
        prepare.HERE / "protocol.md",
        prepare.OUT / "selection-lock.json",
    ]
    study.write_once(
        prepare.OUT / "reader-lock.json",
        dict(
            files={str(p.resolve().relative_to(study.ROOT)): study.filehash(p) for p in code},
            native=NATIVE,
            source=ARMS,
            allowance=900,
            procedure="Previous study runfile with its original ranker, 85-token crop, citation and complete packet. "
            "Only file path, budget and requested arms change. Extra unused indices omitted.",
        ),
    )


def run(panel):
    freeze()
    root = prepare.OUT / panel
    save = root / "openings"
    save.mkdir(exist_ok=True)
    rows = study.read(root / "neutral.json")
    original_build = reader.build

    def relevant(source, bounds):
        units = original_build(source, bounds)
        return {a: units[a] for a in ("flat85", "flat190", "flat425", "paragraph", "shifted")}

    with ExitStack() as stack:
        stack.enter_context(patch.multiple(search, CAPS=(900,), ARMS=tuple(ARMS), OUT=root))
        stack.enter_context(patch.object(reader, "build", relevant))
        enc = stack.enter_context(DenseEncoder("/private/tmp/fli-paper-para-confirm-" + panel + ".sqlite"))
        for i, q in enumerate(rows, 1):
            path = save / (q["id"] + ".json.gz")
            if not path.exists():
                r = search.runfile({**q, "questions": [q]}, enc)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(
                    gzip.compress(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
                )
                tmp.replace(path)
            if i % 8 == 0:
                print(panel, i, "of", len(rows), flush=True)
    study.write_once(
        root / "retrieval-lock.json",
        dict(
            reader=study.filehash(prepare.OUT / "reader-lock.json"),
            files={q["id"]: study.filehash(save / (q["id"] + ".json.gz")) for q in rows},
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
