"""Replay the original full development reader on the first hash-reserved file of each fresh panel."""

import argparse
import gzip
import json
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.paragraph_transfer import search
from demo.library_transfer.reader import DenseEncoder

from . import prepare, retrieve


def verify(panel):
    root = prepare.OUT / panel
    q = study.read(root / "neutral.json")[0]
    uid = q["id"]
    original = root / "openings" / (uid + ".json.gz")
    expected = json.loads(gzip.decompress(original.read_bytes()))
    assert len(expected["rows"]) == 1 and expected["rows"][0]["id"] == uid
    with (
        patch.object(search, "OUT", root),
        DenseEncoder("/private/tmp/fli-paper-para-confirm-" + panel + ".sqlite") as enc,
    ):
        direct = json.loads(json.dumps(search.runfile({**q, "questions": [q]}, enc)))
    for k in (
        "source",
        "sourceTokens",
        "characters",
        "units",
        "reachable",
        "displacedBoundaryOverlap",
        "bundleBoundaryOverlap",
    ):
        assert direct[k] == expected[k]
    matched = {}
    for arm in retrieve.ARMS:
        key = arm + "/900"
        views = [x["rows"][0]["views"][key] for x in (expected, direct)]
        for field in ("ranges", "sha256", "tokens"):
            assert views[0][field] == views[1][field]
        matched[arm] = views[0]["sha256"]
    study.write_once(
        root / "direct-reader-parity.json",
        dict(
            source=q["sha256"],
            question=uid,
            spansAndRendering=matched,
            sharedEvidenceBudget=900,
            algorithm=study.filehash(Path(search.__file__)),
            method=study.filehash(Path(__file__)),
            compactSourceReceipt=study.filehash(original),
            readerFreeze=study.filehash(prepare.OUT / "reader-lock.json"),
        ),
    )
    print(panel, "Direct full-reader parity confirmed for", len(matched), "packet types", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    verify(cli.parse_args().panel)
